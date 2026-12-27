package org.fiercoin.wallet;

import android.Manifest;

/** Android 8 and 9: asks whether the app may save to Downloads and Pictures. That has to happen on the main thread, not the page's bridge thread. */
final class AskTask implements Runnable {
    private final MainActivity activity;

    AskTask(MainActivity activity) {
        this.activity = activity;
    }

    @Override
    public void run() {
        activity.requestPermissions(new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE}, MainActivity.REQ_STORAGE);
    }
}
