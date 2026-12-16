package io.github.taekpopo.lounge;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.Typeface;
import android.media.MediaScannerConnection;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.util.Base64;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;

/**
 * 보드게임 라운지 앱.
 *
 * 게임 화면과 규칙은 모두 서버(사이트)에서 받아 온다. 앱은 사이트를 꽉 찬 화면으로 열어 주는 창이고,
 * 사이트만으로는 할 수 없는 일(초대 보내기, 게임 중 화면 켜 두기, 그림 저장, 뒤로 버튼)만 맡는다.
 * 그래서 게임을 고치거나 새 게임을 추가해도 앱을 다시 설치할 필요가 없다.
 *
 * 사이트의 public/app.js 는 window.BoardGameApp 이 있으면 앱 안에서 열린 것으로 보고 아래 Bridge 를 쓴다.
 */
public class MainActivity extends Activity {
    private static final int MATCH = ViewGroup.LayoutParams.MATCH_PARENT;
    private static final int WRAP = ViewGroup.LayoutParams.WRAP_CONTENT;
    private static final int ASK_STORAGE = 1;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private WebView web;
    private LinearLayout cover;       // 처음 불러올 때와 연결에 실패했을 때 웹 화면을 덮는 화면
    private ProgressBar spinner;
    private TextView message;
    private Button retry;
    private String home;
    private String siteHost;
    private volatile boolean onSite;  // 지금 열린 페이지가 우리 사이트인지 (다른 페이지에는 Bridge 를 쓰지 못하게)
    private boolean failed;
    private long backAt;
    private String pendingImage;      // 저장 권한을 묻는 동안 기다리는 이미지 (안드로이드 9 이하)
    private String pendingName;

    private final Runnable slowHint = () -> {
        if (!failed && cover.getVisibility() == View.VISIBLE) message.setText(R.string.waking);
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        home = getString(R.string.site_url);
        siteHost = Uri.parse(home).getHost();
        buildViews();
        setUpWeb();
        load();
    }

    // ------------------------------------------------------------------ 화면

    private void buildViews() {
        FrameLayout root = new FrameLayout(this);

        web = new WebView(this);
        web.setBackgroundColor(getColor(R.color.page));
        root.addView(web, new FrameLayout.LayoutParams(MATCH, MATCH));

        cover = new LinearLayout(this);
        cover.setOrientation(LinearLayout.VERTICAL);
        cover.setGravity(Gravity.CENTER);
        cover.setBackgroundColor(getColor(R.color.page));
        cover.setPadding(dp(32), dp(32), dp(32), dp(32));
        cover.setClickable(true);   // 덮개 아래의 웹 화면이 눌리지 않게

        TextView title = new TextView(this);
        title.setText("\u25D0 " + getString(R.string.app_name));
        title.setTextColor(getColor(R.color.text));
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 22);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        cover.addView(title, margins(0, 0, 0, dp(28)));

        spinner = new ProgressBar(this);
        cover.addView(spinner, margins(0, 0, 0, 0));

        message = new TextView(this);
        message.setTextColor(getColor(R.color.muted));
        message.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        message.setGravity(Gravity.CENTER);
        message.setLineSpacing(0, 1.25f);
        cover.addView(message, margins(0, dp(18), 0, 0));

        retry = new Button(this);
        retry.setText(R.string.retry);
        retry.setOnClickListener(v -> load());
        cover.addView(retry, margins(0, dp(22), 0, 0));

        root.addView(cover, new FrameLayout.LayoutParams(MATCH, MATCH));
        setContentView(root);
    }

    private LinearLayout.LayoutParams margins(int l, int t, int r, int b) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(WRAP, WRAP);
        lp.setMargins(l, t, r, b);
        return lp;
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    private void showCover(boolean error) {
        ui.removeCallbacks(slowHint);
        cover.setVisibility(View.VISIBLE);
        spinner.setVisibility(error ? View.GONE : View.VISIBLE);
        retry.setVisibility(error ? View.VISIBLE : View.GONE);
        message.setText(error ? R.string.offline : R.string.loading);
        if (!error) ui.postDelayed(slowHint, 4000);
    }

    private void hideCover() {
        ui.removeCallbacks(slowHint);
        cover.setVisibility(View.GONE);
    }

    // ------------------------------------------------------------------ 웹 화면

    @SuppressLint("SetJavaScriptEnabled")
    private void setUpWeb() {
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);                 // 이름·방 기억 (localStorage)
        s.setMediaPlaybackRequiresUserGesture(false); // 딱 다섯 종소리
        s.setTextZoom(100);                           // 휴대폰 글자 크기 설정 때문에 게임판이 깨지지 않게
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setUserAgentString(s.getUserAgentString() + " BoardGameLounge/" + versionName());

        web.addJavascriptInterface(new Bridge(), "BoardGameApp");
        web.setWebChromeClient(new WebChromeClient());   // confirm() 같은 확인 창을 띄우려면 필요
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri url = request.getUrl();
                if (isSite(url)) return false;
                openOutside(url);   // 다른 사이트 링크는 휴대폰 브라우저로
                return true;
            }

            @Override
            public void onPageStarted(WebView view, String url, Bitmap favicon) {
                onSite = isSite(Uri.parse(url));
                keepAwake(false);   // 새로 연 페이지는 아직 방에 들어가지 않은 상태
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                if (!failed) hideCover();
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) fail();
            }

            @Override
            public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
                if (request.isForMainFrame() && response.getStatusCode() >= 500) fail();
            }
        });
    }

    private void load() {
        failed = false;
        showCover(false);
        web.loadUrl(home);
    }

    private void fail() {
        failed = true;
        showCover(true);
    }

    private boolean isSite(Uri url) {
        return url != null && "https".equals(url.getScheme()) && siteHost.equalsIgnoreCase(url.getHost());
    }

    private void openOutside(Uri url) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, url));
        } catch (ActivityNotFoundException e) {
            Toast.makeText(this, R.string.no_app, Toast.LENGTH_SHORT).show();
        }
    }

    private void keepAwake(boolean on) {
        if (on) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }

    private String versionName() {
        try {
            return getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
        } catch (PackageManager.NameNotFoundException e) {
            return "1";
        }
    }

    // ------------------------------------------------------------------ 사이트에서 부르는 기능

    private final class Bridge {
        /** 초대 문구를 카카오톡 등으로 보내기 (휴대폰 공유 창) */
        @JavascriptInterface
        public void share(final String text) {
            if (!onSite || text == null) return;
            ui.post(() -> {
                Intent send = new Intent(Intent.ACTION_SEND)
                        .setType("text/plain")
                        .putExtra(Intent.EXTRA_TEXT, text);
                try {
                    startActivity(Intent.createChooser(send, getString(R.string.share_title)));
                } catch (ActivityNotFoundException e) {
                    Toast.makeText(MainActivity.this, R.string.no_app, Toast.LENGTH_SHORT).show();
                }
            });
        }

        /** 방에 있는 동안 화면이 꺼지지 않게 */
        @JavascriptInterface
        public void keepAwake(final boolean on) {
            if (!onSite) return;
            ui.post(() -> MainActivity.this.keepAwake(on));
        }

        /** 그림 릴레이 이미지(data:image/png;base64,...)를 사진첩에 저장 */
        @JavascriptInterface
        public void saveImage(final String dataUrl, final String name) {
            if (!onSite || dataUrl == null) return;
            ui.post(() -> {
                if (Build.VERSION.SDK_INT < 29
                        && checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) != PackageManager.PERMISSION_GRANTED) {
                    pendingImage = dataUrl;
                    pendingName = name;
                    requestPermissions(new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE}, ASK_STORAGE);
                    return;
                }
                saveImageNow(dataUrl, name);
            });
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode != ASK_STORAGE || pendingImage == null) return;
        if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
            saveImageNow(pendingImage, pendingName);
        } else {
            Toast.makeText(this, R.string.save_denied, Toast.LENGTH_LONG).show();
        }
        pendingImage = null;
        pendingName = null;
    }

    private void saveImageNow(final String dataUrl, final String name) {
        final String album = getString(R.string.app_name);
        new Thread(() -> {
            boolean ok;
            try {
                byte[] png = Base64.decode(dataUrl.substring(dataUrl.indexOf(',') + 1), Base64.DEFAULT);
                String file = fileName(name);
                if (Build.VERSION.SDK_INT >= 29) {
                    ContentResolver cr = getContentResolver();
                    ContentValues v = new ContentValues();
                    v.put(MediaStore.Images.Media.DISPLAY_NAME, file);
                    v.put(MediaStore.Images.Media.MIME_TYPE, "image/png");
                    v.put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/" + album);
                    v.put(MediaStore.Images.Media.IS_PENDING, 1);
                    Uri uri = cr.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, v);
                    if (uri == null) throw new IOException("insert");
                    try (OutputStream out = cr.openOutputStream(uri)) {
                        if (out == null) throw new IOException("open");
                        out.write(png);
                    }
                    v.clear();
                    v.put(MediaStore.Images.Media.IS_PENDING, 0);
                    cr.update(uri, v, null, null);
                } else {
                    @SuppressWarnings("deprecation")
                    File dir = new File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_PICTURES), album);
                    if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException("mkdirs");
                    File f = new File(dir, file);
                    try (FileOutputStream out = new FileOutputStream(f)) {
                        out.write(png);
                    }
                    MediaScannerConnection.scanFile(this, new String[]{f.getAbsolutePath()}, new String[]{"image/png"}, null);
                }
                ok = true;
            } catch (Exception e) {
                ok = false;
            }
            final boolean done = ok;
            ui.post(() -> Toast.makeText(MainActivity.this, done ? R.string.saved : R.string.save_failed, Toast.LENGTH_LONG).show());
        }).start();
    }

    private static String fileName(String name) {
        String n = name == null ? "" : name.replaceAll("[\\\\/:*?\"<>|\\s]+", "_");
        if (n.length() > 80) n = n.substring(0, 80);
        if (n.isEmpty()) n = "image";
        return n.toLowerCase().endsWith(".png") ? n : n + ".png";
    }

    // ------------------------------------------------------------------ 앱 생명 주기

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        // 사이트는 한 페이지 안에서 화면만 바꾸므로 '뒤로'는 앱 닫기. 게임 중 실수로 닫히지 않게 두 번 눌러야 닫힌다
        long now = System.currentTimeMillis();
        if (now - backAt < 2000) {
            super.onBackPressed();
            return;
        }
        backAt = now;
        Toast.makeText(this, R.string.back_again, Toast.LENGTH_SHORT).show();
    }

    @Override
    protected void onResume() {
        super.onResume();
        web.onResume();
    }

    @Override
    protected void onPause() {
        web.onPause();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        ui.removeCallbacksAndMessages(null);
        web.destroy();
        super.onDestroy();
    }
}
