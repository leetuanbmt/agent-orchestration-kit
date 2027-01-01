"""Common native-companion fixture utilities; no user credentials or workspaces."""
import subprocess

def run(args, *, env=None, cwd=None, timeout=90, secret=False):
    try:
        completed = subprocess.run(args, cwd=cwd, env=env, capture_output=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        # TimeoutExpired includes the full command and captured output. Do not
        # expose a pairing code through a secret-input failure traceback.
        if secret:
            raise RuntimeError("emulator test input failed") from None
        raise
    if completed.returncode:
        if secret:
            raise RuntimeError("emulator test input failed")
        raise RuntimeError(f"{args[:3]} failed: {completed.stderr[-1000:].decode(errors='replace')}")
    return completed.stdout


def certs(root):
    ca, ca_key, chain, key, csr = [root / name for name in ("ca.pem", "ca.key", "leaf.pem", "leaf.key", "leaf.csr")]
    # OpenSSL and macOS LibreSSL both support config-file extensions.
    config = root / "ca.cnf"
    config.write_text("[req]\ndistinguished_name=dn\nprompt=no\nx509_extensions=ca_ext\n"
                      "[dn]\nCN=AOK Disposable Emulator Test CA\n[ca_ext]\n"
                      "basicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n")
    run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
         "-config", str(config), "-out", str(ca), "-keyout", str(ca_key)])
    run(["openssl", "req", "-new", "-newkey", "rsa:2048", "-nodes",
         "-subj", "/CN=localhost", "-out", str(csr), "-keyout", str(key)])
    extensions = root / "leaf.ext"
    extensions.write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectAltName=DNS:localhost\n")
    run(["openssl", "x509", "-req", "-in", str(csr), "-CA", str(ca), "-CAkey", str(ca_key),
         "-CAcreateserial", "-days", "1", "-extfile", str(extensions), "-out", str(chain)])
    return ca, chain, key
