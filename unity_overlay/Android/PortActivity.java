package local.port;

import android.content.ClipData;
import android.content.Intent;
import android.database.Cursor;
import android.media.AudioManager;
import android.net.Uri;
import android.os.Bundle;
import android.provider.DocumentsContract;
import android.provider.OpenableColumns;
import android.view.KeyEvent;
import com.unity3d.player.UnityPlayer;
import com.unity3d.player.UnityPlayerActivity;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
import java.util.zip.ZipOutputStream;

// Our own code.
// - Volume keys: Unity's player view consumes every key event, so on the RG505 the volume buttons did nothing in game.
//   They go straight to Android's media volume here; every other key goes to Unity exactly as before.
// - Save files (PortShim/SavesShim.cs): export/import through Android's own folder and file pickers (Storage Access
//   Framework), so no storage permission is needed. Results go back to Unity as messages to "PortSavesBridge".
public class PortActivity extends UnityPlayerActivity {
    static final int REQ_EXPORT = 7101, REQ_IMPORT = 7102;
    static final String BRIDGE = "PortSavesBridge";
    static final long MAX_FILE = 32L << 20; // biggest save file is MapFog_N (~8 MB)
    String exportDir, exportPrefix;
    String[] exportSlots;

    @Override
    protected void onCreate(Bundle state) {
        installBuiltinSave(); // before the player starts: the game reads its slots at startup
        super.onCreate(state);
        setVolumeControlStream(AudioManager.STREAM_MUSIC);
    }

    // Built-in save (chosen when the APK was built: assets/PortSave/{Slot,Progression,MapFog}): on the first launch it
    // goes into the first empty slot; never overwrites a save, and never comes back once handled (marker file).
    void installBuiltinSave() {
        File dir = getExternalFilesDir(null), marker = new File(dir, "port_builtin_save_done");
        if (dir == null || marker.exists()) return;
        try {
            String[] files = getAssets().list("PortSave");
            if (files == null || files.length == 0) return;
            for (int k = 0; k < 3; k++) {
                File slot = new File(dir, "Slot_" + k);
                if (slot.exists() && readText(slot).contains("\"hasData\":true")) continue;
                for (String f : files)
                    try (InputStream in = getAssets().open("PortSave/" + f); OutputStream out = new FileOutputStream(new File(dir, f + "_" + k))) {
                        copy(in, out);
                    }
                if (!java.util.Arrays.asList(files).contains("MapFog")) new File(dir, "MapFog_" + k).delete(); // no stale fog
                android.util.Log.i("PortSave", "built-in save installed into slot " + (char) ('A' + k));
                break;
            }
            marker.createNewFile(); // also when all 3 slots were full: the player's own saves win
        } catch (IOException e) {
            android.util.Log.e("PortSave", "built-in save failed", e);
        }
    }

    static String readText(File f) throws IOException {
        try (InputStream in = new FileInputStream(f)) {
            java.io.ByteArrayOutputStream b = new java.io.ByteArrayOutputStream();
            copy(in, b);
            return b.toString("UTF-8");
        }
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent event) {
        int direction;
        switch (event.getKeyCode()) {
            case KeyEvent.KEYCODE_VOLUME_UP: direction = AudioManager.ADJUST_RAISE; break;
            case KeyEvent.KEYCODE_VOLUME_DOWN: direction = AudioManager.ADJUST_LOWER; break;
            case KeyEvent.KEYCODE_VOLUME_MUTE: direction = AudioManager.ADJUST_TOGGLE_MUTE; break;
            default: return super.dispatchKeyEvent(event);
        }
        if (event.getAction() == KeyEvent.ACTION_DOWN)
            ((AudioManager) getSystemService(AUDIO_SERVICE))
                .adjustStreamVolume(AudioManager.STREAM_MUSIC, direction, AudioManager.FLAG_SHOW_UI);
        return true;
    }

    // Called from Unity: saveDir = persistentDataPath, prefix = game name, slots = slot indices ("0".."2").
    public void exportSaves(String saveDir, String prefix, String[] slots) {
        exportDir = saveDir; exportPrefix = prefix; exportSlots = slots;
        runOnUiThread(() -> startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE), REQ_EXPORT));
    }

    // Called from Unity: pick one .zip, or the loose save files (e.g. copied from the PC save folder).
    public void importSaves() {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        runOnUiThread(() -> startActivityForResult(i, REQ_IMPORT));
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req != REQ_EXPORT && req != REQ_IMPORT) return;
        if (res != RESULT_OK || data == null) { send("OnPickCancelled", ""); return; }
        new Thread(() -> {
            try {
                if (req == REQ_EXPORT) send("OnExported", export(data.getData()));
                else send("OnImportPicked", unpack(data));
            } catch (Exception e) {
                send("OnSavesError", e.getClass().getSimpleName() + ": " + e.getMessage());
            }
        }).start();
    }

    static void send(String method, String arg) { UnityPlayer.UnitySendMessage(BRIDGE, method, arg); }

    // One zip per slot: "<game> - Slot A - <date>.zip" (letters as in the game) holding Slot_k, Progression_k, MapFog_k (the game's own names).
    String export(Uri tree) throws IOException {
        Uri dir = DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree));
        String date = new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date());
        int n = 0;
        for (String k : exportSlots) {
            String name = exportPrefix + " - Slot " + (char) ('A' + Integer.parseInt(k)) + " - " + date + ".zip";
            Uri doc = DocumentsContract.createDocument(getContentResolver(), dir, "application/zip", name);
            if (doc == null) throw new IOException("cannot create " + name);
            try (ZipOutputStream z = new ZipOutputStream(getContentResolver().openOutputStream(doc))) {
                for (String base : new String[] {"Slot_", "Progression_", "MapFog_"}) {
                    File f = new File(exportDir, base + k);
                    if (!f.isFile()) continue;
                    z.putNextEntry(new ZipEntry(f.getName()));
                    try (InputStream in = new FileInputStream(f)) { copy(in, z); }
                    z.closeEntry();
                }
            }
            n++;
        }
        return String.valueOf(n);
    }

    // Copies the picked save files (or a picked zip's entries) into a clean cache folder; Unity validates them there.
    String unpack(Intent data) throws IOException {
        File out = new File(getCacheDir(), "port_import");
        File[] old = out.listFiles();
        if (old != null) for (File f : old) f.delete();
        if (!out.isDirectory() && !out.mkdirs()) throw new IOException("cannot create " + out);
        List<Uri> uris = new ArrayList<>();
        ClipData clip = data.getClipData();
        if (clip != null) for (int i = 0; i < clip.getItemCount(); i++) uris.add(clip.getItemAt(i).getUri());
        else if (data.getData() != null) uris.add(data.getData());
        for (Uri u : uris) {
            String name = displayName(u);
            try (InputStream in = getContentResolver().openInputStream(u)) {
                if (name.toLowerCase(Locale.US).endsWith(".zip")) {
                    ZipInputStream z = new ZipInputStream(in);
                    for (ZipEntry e; (e = z.getNextEntry()) != null; )
                        if (!e.isDirectory()) keep(new File(e.getName()).getName(), z, out); // base name only: no paths
                } else keep(name, in, out);
            }
        }
        return out.getAbsolutePath();
    }

    static void keep(String name, InputStream in, File dir) throws IOException {
        if (!name.matches("(Slot|Progression|MapFog)_[0-9]")) return; // only the game's own save file names
        try (OutputStream o = new FileOutputStream(new File(dir, name))) { copy(in, o); }
    }

    String displayName(Uri u) {
        try (Cursor c = getContentResolver().query(u, new String[] {OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst() && c.getString(0) != null) return c.getString(0);
        }
        return u.getLastPathSegment() == null ? "" : u.getLastPathSegment();
    }

    static void copy(InputStream in, OutputStream out) throws IOException {
        byte[] buf = new byte[65536];
        long total = 0;
        for (int r; (r = in.read(buf)) > 0; ) {
            if ((total += r) > MAX_FILE) throw new IOException("file too large for a save");
            out.write(buf, 0, r);
        }
    }
}
