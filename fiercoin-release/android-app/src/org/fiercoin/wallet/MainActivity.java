package org.fiercoin.wallet;

import android.Manifest;
import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentValues;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.PowerManager;
import android.provider.MediaStore;
import android.provider.Settings;
import android.webkit.JavascriptInterface;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

public class MainActivity extends Activity {
    static final int REQ_STORAGE = 4; // ChromeClient has 2 and 3

    private WebView web;
    private ChromeClient chrome;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
        }
        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(true);
        web.setWebViewClient(new WebViewClient());
        chrome = new ChromeClient(this); // dialogs, camera for QR scanning, picture picker
        web.setWebChromeClient(chrome);
        s.setMediaPlaybackRequiresUserGesture(false);
        Bridge bridge = new Bridge(this);
        web.addJavascriptInterface(bridge, "Fier");
        web.loadUrl("file:///android_asset/index.html");
        setContentView(web);
        // The page starts the node too. But a slow phone draws the page first, for so long that Android would say
        // "FierCoin isn't responding".
        try {
            bridge.start();
        } catch (IllegalStateException e) {
            // The phone was locked at this very moment. The page tries again.
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] results) {
        boolean granted = results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED;
        if (requestCode == ChromeClient.REQ_CAMERA && chrome != null) chrome.onCameraPermission(granted);
        if (requestCode == REQ_STORAGE) web.evaluateJavascript("storageAnswer(" + granted + ")", null);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == ChromeClient.REQ_PICK_IMAGE && chrome != null) {
            chrome.onImagePicked(resultCode == RESULT_OK && data != null ? data.getData() : null);
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    @Override
    public void onBackPressed() {
        moveTaskToBack(true); // keep the node running when leaving the app
    }

    // With these two, the page knows whether the app is on the screen (document.hidden). Without them it doesn't notice
    // that the screen is off: Android stops the app then, but its window still counts as visible.
    @Override
    protected void onStart() {
        super.onStart();
        web.onResume();
    }

    @Override
    protected void onStop() {
        super.onStop();
        web.onPause();
    }

    @Override
    protected void onDestroy() {
        web.destroy(); // or this page would go on working next to the one of a new screen
        super.onDestroy();
    }

    /** Android's print screen for the page (a printer, or Save as PDF). */
    void printPage(String title) {
        android.print.PrintManager pm = (android.print.PrintManager) getSystemService(PRINT_SERVICE);
        if (pm == null || web == null) return;
        String name = title == null || title.isEmpty() ? "FierCoin" : title;
        pm.print(name, web.createPrintDocumentAdapter(name), new android.print.PrintAttributes.Builder().build());
    }

}
