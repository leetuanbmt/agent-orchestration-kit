package dev.aok.companion;

import android.app.Activity;
import android.content.Context;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.view.inputmethod.InputMethodManager;
import android.webkit.CookieManager;
import android.webkit.SslErrorHandler;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebStorage;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.net.http.SslError;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.ByteArrayInputStream;
import java.util.Collections;

/** Native read-only companion. The chosen HTTPS host owns all task data and authority. */
public final class MainActivity extends Activity {
    private static final int INK = Color.rgb(26, 42, 59);
    private static final int BACKGROUND = Color.rgb(244, 246, 248);
    private WebView web;
    private Origin origin;
    private LinearLayout root;
    private ProgressBar spinner;
    private TextView status;
    private boolean active;
    private int generation;
    private boolean navigationFailed;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        // Never restore a WebView back stack, pairing form, endpoint or session across process restarts.
        WebView.setWebContentsDebuggingEnabled(false);
        CookieManager.getInstance().setAcceptCookie(true);
        WebStorage.getInstance().deleteAllData();
        CookieManager.getInstance().removeAllCookies(ignored -> {});
        showSetup("");
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private LinearLayout layout(boolean reset) {
        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BACKGROUND);
        root.setFitsSystemWindows(true);
        if (Build.VERSION.SDK_INT >= 35) {
            root.setOnApplyWindowInsetsListener((view, insets) -> {
                android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars()
                    | WindowInsets.Type.displayCutout());
                view.setPadding(bars.left, bars.top, bars.right,
                    Math.max(bars.bottom, insets.getInsets(WindowInsets.Type.ime()).bottom));
                return WindowInsets.CONSUMED;
            });
        }
        if (reset) setContentView(root);
        return root;
    }

    private TextView label(String value, float size) {
        TextView text = new TextView(this);
        text.setText(value);
        text.setTextSize(size);
        text.setTextColor(INK);
        return text;
    }

    private void showSetup(String previous) {
        active = false;
        origin = null;
        spinner = null;
        status = null;
        LinearLayout parent = layout(true);
        ScrollView scroll = new ScrollView(this);
        parent.addView(scroll, new LinearLayout.LayoutParams(-1, -1));
        LinearLayout form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(dp(24), dp(30), dp(24), dp(24));
        scroll.addView(form);
        TextView title = label("AOK Companion", 28);
        title.setTypeface(null, android.graphics.Typeface.BOLD);
        form.addView(title);
        TextView intro = label("Your engineering workspace, on your phone.", 16);
        intro.setPadding(0, dp(6), 0, dp(28));
        form.addView(intro);
        form.addView(label("Connect to an AOK host", 20));
        TextView explanation = label(
            "Use the HTTPS address printed by your AOK companion server. Pair on the next screen with the one-time code. This app cannot execute agents or approve work.", 15);
        explanation.setPadding(0, dp(10), 0, dp(18));
        form.addView(explanation);
        EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setHint("https://host.example:8766");
        input.setContentDescription("Host HTTPS origin");
        input.setSaveEnabled(false);
        input.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        input.setText(previous);
        form.addView(input, new LinearLayout.LayoutParams(-1, -2));
        TextView error = label("", 14);
        error.setTextColor(Color.rgb(149, 35, 30));
        error.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        form.addView(error);
        Button connect = new Button(this);
        connect.setText("Connect");
        connect.setAllCaps(false);
        connect.setMinHeight(dp(52));
        form.addView(connect, new LinearLayout.LayoutParams(-1, -2));
        TextView warning = label("Connect only to a host you control. TLS certificates are verified by your device; unsafe connections are rejected.", 14);
        warning.setPadding(0, dp(16), 0, 0);
        form.addView(warning);
        connect.setOnClickListener(v -> {
            try {
                Origin selected = Origin.parse(input.getText().toString());
                ((InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE))
                    .hideSoftInputFromWindow(input.getWindowToken(), 0);
                connect(selected);
            } catch (IllegalArgumentException e) {
                error.setText(e.getMessage());
            }
        });
    }

    private void connect(Origin selected) {
        final int current = ++generation;
        active = true;
        origin = selected;
        LinearLayout container = layout(true);
        LinearLayout bar = new LinearLayout(this);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(12), dp(4), dp(12), dp(4));
        TextView title = label("AOK · Observer", 16);
        title.setTypeface(null, android.graphics.Typeface.BOLD);
        bar.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        Button retry = new Button(this);
        retry.setText("Reload");
        retry.setAllCaps(false);
        retry.setOnClickListener(v -> {
            if (web != null) {
                navigationFailed = false;
                status.setText("Loading workspace…");
                // Never resubmit a previously entered pair code after network failure.
                web.loadUrl(selected.url());
            }
        });
        bar.addView(retry);
        Button disconnect = new Button(this);
        disconnect.setText("Disconnect");
        disconnect.setAllCaps(false);
        disconnect.setOnClickListener(v -> disconnect());
        bar.addView(disconnect);
        container.addView(bar);
        status = label("Connecting securely…", 14);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        status.setPadding(dp(12), 0, dp(12), dp(4));
        container.addView(status);
        spinner = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        container.addView(spinner, new LinearLayout.LayoutParams(-1, dp(3)));

        // Android's WebView cookie store is app-private, not a guaranteed in-memory store.
        // Clear it before any host load and on explicit disconnect. Server also expires sessions.
        CookieManager.getInstance().removeAllCookies(ignored -> {
            if (!active || generation != current || isFinishing()) return;
            WebStorage.getInstance().deleteAllData();
            web = new WebView(this);
            web.setSaveEnabled(false);
            web.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
            CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
            WebSettings settings = web.getSettings();
            settings.setJavaScriptEnabled(true);
            settings.setDomStorageEnabled(false);
            settings.setAllowFileAccess(false);
            settings.setAllowContentAccess(false);
            settings.setAllowFileAccessFromFileURLs(false);
            settings.setAllowUniversalAccessFromFileURLs(false);
            settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
            settings.setJavaScriptCanOpenWindowsAutomatically(false);
            settings.setSupportMultipleWindows(false);
            settings.setSaveFormData(false);
            settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
            settings.setGeolocationEnabled(false);
            settings.setMediaPlaybackRequiresUserGesture(true);
            settings.setSafeBrowsingEnabled(true);
            web.setDownloadListener((url, agent, disposition, mime, length) -> report("Downloads are not supported."));
            web.setWebChromeClient(new WebChromeClient() {
                @Override public void onProgressChanged(WebView view, int progress) {
                    if (spinner == null || web != view) return;
                    spinner.setProgress(progress);
                    spinner.setVisibility(progress == 100 ? View.GONE : View.VISIBLE);
                }
                @Override public boolean onCreateWindow(WebView view, boolean dialog, boolean gesture,
                    android.os.Message result) { return false; }
            });
            web.setWebViewClient(new WebViewClient() {
                @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                    if (!selected.permits(req.getUrl().toString())) {
                        report("Navigation outside the paired host was blocked.");
                        return true;
                    }
                    return !req.isForMainFrame();
                }
                @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest req) {
                    if (selected.permits(req.getUrl().toString())) return null;
                    return new WebResourceResponse("text/plain", "utf-8", 403, "Forbidden",
                        Collections.emptyMap(), new ByteArrayInputStream(new byte[0]));
                }
                @Override public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
                    handler.cancel();
                    fail(view, "Certificate verification failed. Check the HTTPS host and its trusted certificate.");
                }
                @Override public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError error) {
                    if (!req.isForMainFrame() || navigationFailed) return;
                    if (error.getErrorCode() == WebViewClient.ERROR_FAILED_SSL_HANDSHAKE) {
                        fail(view, "Certificate verification failed. Check the HTTPS host and its trusted certificate.");
                    } else {
                        fail(view, "Connection failed. Check the host, network and server, then reload.");
                    }
                }
                @Override public void onReceivedHttpError(WebView view, WebResourceRequest req, WebResourceResponse response) {
                    // Pairing errors may carry a useful HTML form. Do not discard it.
                    if (req.isForMainFrame()) {
                        navigationFailed = true;
                        report("Host returned HTTP " + response.getStatusCode() + ". Follow the page or reload.");
                    }
                }
                @Override public void onPageStarted(WebView view, String url, android.graphics.Bitmap icon) {
                    if (!selected.permits(url)) {
                        fail(view, "Navigation outside the paired host was blocked.");
                        return;
                    }
                    navigationFailed = false;
                    report("Loading workspace…");
                }
                @Override public void onPageCommitVisible(WebView view, String url) {
                    if (!navigationFailed && selected.permits(url)) report("Connected to " + selected.url());
                }
                @Override public boolean onRenderProcessGone(WebView view, android.webkit.RenderProcessGoneDetail detail) {
                    // WebView cannot be reused after its renderer exits.
                    if (view.getParent() instanceof LinearLayout) ((LinearLayout) view.getParent()).removeView(view);
                    web = null;
                    view.destroy();
                    disconnect();
                    return true;
                }
            });
            container.addView(web, new LinearLayout.LayoutParams(-1, 0, 1));
            web.loadUrl(selected.url());
        });
    }

    private void report(String message) {
        if (active && status != null) status.setText(message);
    }

    private void fail(WebView view, String message) {
        if (web != view) return;
        navigationFailed = true;
        view.stopLoading();
        if (spinner != null) spinner.setVisibility(View.GONE);
        report(message);
    }

    private void destroyWeb() {
        if (web != null) {
            WebView old = web;
            web = null;
            old.stopLoading();
            old.clearHistory();
            old.clearCache(true);
            if (old.getParent() instanceof LinearLayout) ((LinearLayout) old.getParent()).removeView(old);
            old.destroy();
        }
        WebStorage.getInstance().deleteAllData();
        CookieManager.getInstance().removeAllCookies(ignored -> CookieManager.getInstance().flush());
    }

    private void disconnect() {
        String previous = origin == null ? "" : origin.url();
        generation++;
        active = false;
        destroyWeb();
        showSetup(previous);
    }

    @Override public void onBackPressed() {
        if (active) disconnect();
        else super.onBackPressed();
    }

    @Override public void onDestroy() {
        generation++;
        active = false;
        destroyWeb();
        super.onDestroy();
    }
}
