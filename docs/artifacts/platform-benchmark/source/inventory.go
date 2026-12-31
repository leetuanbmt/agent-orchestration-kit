/*
Targeted comparator for bridge.review._inventory + _fingerprint.
Not a drop-in verifier: it intentionally rejects submodules and malformed UTF-8
rather than approximating their behavior. The benchmark uses ordinary Git files,
symlinks and deleted tracked paths, and explicitly tests assume-unchanged rejection.
*/
package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"syscall"
	"time"
	"unicode/utf8"
)

type row struct {
	Files           int     `json:"files"`
	Digest          string  `json:"digest"`
	Seconds         float64 `json:"seconds"`
	GitSubprocesses int     `json:"git_subprocesses"`
}

func inventory(root string) (map[string]string, error) {
	cmd := exec.Command("git", "-C", root, "ls-files", "-v", "-s", "-z", "--cached", "--others", "--exclude-standard")
	env := []string{}
	// Same controlled fixture environment as the Python worker. Never pass Git
	// configuration overrides inherited from the parent.
	for _, v := range os.Environ() {
		if !strings.HasPrefix(v, "GIT_") {
			env = append(env, v)
		}
	}
	cmd.Env = append(env, "GIT_CONFIG_COUNT=4",
		"GIT_CONFIG_KEY_0=core.fsmonitor", "GIT_CONFIG_VALUE_0=false",
		"GIT_CONFIG_KEY_1=core.hooksPath", "GIT_CONFIG_VALUE_1=/dev/null",
		"GIT_CONFIG_KEY_2=core.ignoreStat", "GIT_CONFIG_VALUE_2=false",
		"GIT_CONFIG_KEY_3=core.fileMode", "GIT_CONFIG_VALUE_3=true",
		"GIT_CONFIG_NOSYSTEM=1", "GIT_CONFIG_GLOBAL=/dev/null")
	b, err := cmd.Output()
	if err != nil {
		return nil, err
	}
	if !utf8.Valid(b) {
		return nil, errors.New("invalid UTF-8 inventory")
	}
	all := map[string]string{}
	for _, v := range bytes.Split(b, []byte{0}) {
		if len(v) == 0 {
			continue
		}
		s := string(v)
		var path, index string
		if strings.HasPrefix(s, "? ") {
			path = s[2:]
		} else {
			parts := strings.SplitN(s, "\t", 2)
			if len(parts) != 2 {
				return nil, errors.New("invalid index entry")
			}
			meta := strings.Fields(parts[0])
			if len(meta) != 4 || meta[0] != "H" || meta[3] != "0" {
				return nil, errors.New("unsupported index flags/stages")
			}
			if meta[1] == "160000" {
				return nil, errors.New("submodule outside comparator scope")
			}
			path, index = parts[1], meta[1]+" "+meta[2]
		}
		if _, exists := all[path]; exists {
			return nil, errors.New("ambiguous index inventory")
		}
		all[path] = index
	}
	return all, nil
}

func fingerprint(root, path, index string) (string, error) {
	p := filepath.Join(root, path)
	info, err := os.Lstat(p)
	if os.IsNotExist(err) {
		if index == "" {
			return "null", nil
		}
		return "missing:" + index, nil
	}
	if err != nil {
		return "", err
	}
	st, ok := info.Sys().(*syscall.Stat_t)
	if !ok {
		return "", errors.New("unsupported stat metadata")
	}
	var digest string
	if info.Mode()&os.ModeSymlink != 0 {
		target, e := os.Readlink(p)
		if e != nil {
			return "", e
		}
		v := sha256.Sum256([]byte(target))
		digest = hex.EncodeToString(v[:])
	} else if info.Mode().IsRegular() {
		parent, e := filepath.EvalSymlinks(filepath.Dir(p))
		if e != nil {
			return "", e
		}
		relative, e := filepath.Rel(root, parent)
		if e != nil || relative == ".." || strings.HasPrefix(relative, "../") {
			return "", errors.New("unsafe parent path")
		}
		f, e := os.Open(p)
		if e != nil {
			return "", e
		}
		h := sha256.New()
		_, copyErr := io.Copy(h, f)
		closeErr := f.Close()
		if copyErr != nil {
			return "", copyErr
		}
		if closeErr != nil {
			return "", closeErr
		}
		digest = hex.EncodeToString(h.Sum(nil))
	} else {
		return "", errors.New("unsupported file kind")
	}
	if index == "" {
		index = "-"
	}
	return fmt.Sprintf("%o:%s:%s", uint64(st.Mode), index, digest), nil
}

func measure(root string) (row, error) {
	start := time.Now()
	inv, err := inventory(root)
	if err != nil {
		return row{}, err
	}
	keys := make([]string, 0, len(inv))
	for k := range inv {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	h := sha256.New()
	for _, k := range keys {
		v, err := fingerprint(root, k, inv[k])
		if err != nil {
			return row{}, err
		}
		fmt.Fprintf(h, "%s\x00%s\x00", k, v)
	}
	return row{len(keys), hex.EncodeToString(h.Sum(nil)), time.Since(start).Seconds(), 1}, nil
}

func main() {
	if len(os.Args) != 3 {
		fmt.Fprintln(os.Stderr, "usage: inventory <fixture-root> <repetitions>")
		os.Exit(2)
	}
	root, err := filepath.Abs(os.Args[1])
	if err == nil {
		root, err = filepath.EvalSymlinks(root)
	}
	n, errN := strconv.Atoi(os.Args[2])
	if err != nil || errN != nil || n < 1 {
		os.Exit(2)
	}
	for i := 0; i < n; i++ {
		r, e := measure(root)
		if e != nil {
			fmt.Fprintln(os.Stderr, e)
			os.Exit(1)
		}
		if e = json.NewEncoder(os.Stdout).Encode(r); e != nil {
			panic(e)
		}
	}
}
