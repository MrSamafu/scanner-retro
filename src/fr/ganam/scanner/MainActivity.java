package fr.ganam.scanner;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import java.io.ByteArrayInputStream;
import java.io.IOException;

/** Affiche l'appli contenue dans assets/www. Tout le calcul se fait sur le telephone. */
public class MainActivity extends Activity {
    private static final String HOTE = "appassets.androidplatform.net";
    private static final int CAMERA = 1, GALERIE = 2;
    private WebView web;
    private PermissionRequest attente;
    private ValueCallback<Uri[]> fichier;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        web = new WebView(this);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                return HOTE.equals(u.getHost()) ? asset(u.getPath()) : null;
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView v, String url) {
                return !HOTE.equals(Uri.parse(url).getHost());
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(final PermissionRequest r) {
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        demande(r);
                    }
                });
            }

            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                if (fichier != null) fichier.onReceiveValue(null);
                fichier = cb;
                Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType("image/*");
                try {
                    startActivityForResult(Intent.createChooser(i, "Choisir une image"), GALERIE);
                } catch (RuntimeException e) {
                    fichier = null;
                    cb.onReceiveValue(null);
                }
                return true;
            }
        });
        web.loadUrl("https://" + HOTE + "/index.html");
    }

    private WebResourceResponse asset(String chemin) {
        String f = chemin == null || chemin.equals("/") ? "index.html" : chemin.substring(1);
        String t = f.endsWith(".html") ? "text/html"
                : f.endsWith("js") ? "text/javascript"
                : f.endsWith(".json") ? "application/json"
                : f.endsWith(".wasm") ? "application/wasm"
                : f.endsWith(".woff2") ? "font/woff2" : "application/octet-stream";
        boolean texte = t.startsWith("text/") || t.endsWith("json");
        try {
            return new WebResourceResponse(t, texte ? "utf-8" : null, getAssets().open("www/" + f));
        } catch (IOException e) {
            return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", null,
                    new ByteArrayInputStream(new byte[0]));
        }
    }

    /** N'accorde que la video, et seulement a la page de l'appli. */
    private void demande(PermissionRequest r) {
        boolean video = false;
        for (String x : r.getResources()) video |= PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(x);
        if (!video || !HOTE.equals(r.getOrigin().getHost())) {
            r.deny();
        } else if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            r.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
        } else {
            if (attente != null) attente.deny();
            attente = r;
            requestPermissions(new String[]{Manifest.permission.CAMERA}, CAMERA);
        }
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] p, int[] res) {
        if (code != CAMERA || attente == null) return;
        PermissionRequest r = attente;
        attente = null;
        if (res.length > 0 && res[0] == PackageManager.PERMISSION_GRANTED)
            r.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
        else r.deny();
    }

    @Override
    protected void onActivityResult(int code, int res, Intent d) {
        if (code != GALERIE || fichier == null) return;
        Uri u = res == RESULT_OK && d != null ? d.getData() : null;
        fichier.onReceiveValue(u == null ? null : new Uri[]{u});
        fichier = null;
    }

    @Override
    public void onBackPressed() {
        web.evaluateJavascript("window.retour?window.retour():false", new ValueCallback<String>() {
            @Override
            public void onReceiveValue(String v) {
                if (!"true".equals(v)) finish();
            }
        });
    }

    @Override
    protected void onDestroy() {
        web.destroy();
        super.onDestroy();
    }
}
