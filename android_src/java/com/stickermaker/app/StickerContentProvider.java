package com.stickermaker.app;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.content.UriMatcher;
import android.content.res.AssetFileDescriptor;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.text.TextUtils;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;

/**
 * Dynamic WhatsApp Sticker ContentProvider backed by internal storage (`filesDir/packs.json`).
 *
 * Python (PackRepository) atomically writes packs.json and WebP/PNG assets into
 * `context.getFilesDir()/packs/<pack_id>/`; WhatsApp queries this provider when the
 * user taps "Add to WhatsApp".
 */
public class StickerContentProvider extends ContentProvider {

    private static final String TAG = "StickerContentProvider";

    public static final String AUTHORITY = "com.stickermaker.app.stickercontentprovider";

    // WhatsApp required column names — must match official spec verbatim.
    public static final String STICKER_PACK_IDENTIFIER_IN_QUERY = "sticker_pack_identifier";
    public static final String STICKER_PACK_NAME_IN_QUERY = "sticker_pack_name";
    public static final String STICKER_PACK_PUBLISHER_IN_QUERY = "sticker_pack_publisher";
    public static final String STICKER_PACK_ICON_IN_QUERY = "sticker_pack_icon";
    public static final String ANDROID_APP_DOWNLOAD_LINK_IN_QUERY = "android_play_store_link";
    public static final String IOS_APP_DOWNLOAD_LINK_IN_QUERY = "ios_app_download_link";
    public static final String PUBLISHER_EMAIL = "sticker_pack_publisher_email";
    public static final String PUBLISHER_WEBSITE = "sticker_pack_publisher_website";
    public static final String PRIVACY_POLICY_WEBSITE = "sticker_pack_privacy_policy_website";
    public static final String LICENSE_AGREEMENT_WEBSITE = "sticker_pack_license_agreement_website";
    public static final String IMAGE_DATA_VERSION = "image_data_version";
    public static final String AVOID_CACHE = "android_pack_avoid_cache";
    public static final String ANIMATED_STICKER_PACK = "animated_sticker_pack";

    public static final String STICKER_FILE_NAME_IN_QUERY = "sticker_file_name";
    public static final String STICKER_FILE_EMOJI_IN_QUERY = "sticker_emoji";
    public static final String STICKER_FILE_ACCESSIBILITY_TEXT_IN_QUERY = "sticker_accessibility_text";

    private static final String METADATA = "metadata";
    private static final String STICKERS = "stickers";
    private static final String STICKERS_ASSET = "stickers_asset";

    private static final int METADATA_CODE = 1;
    private static final int METADATA_CODE_FOR_SINGLE_PACK = 2;
    private static final int STICKERS_CODE = 3;
    private static final int STICKERS_ASSET_CODE = 4;

    private static final Pattern SAFE_SEGMENT = Pattern.compile("^[A-Za-z0-9_.\\-]{1,128}$");

    private final UriMatcher uriMatcher = new UriMatcher(UriMatcher.NO_MATCH);

    @Override
    public boolean onCreate() {
        uriMatcher.addURI(AUTHORITY, METADATA, METADATA_CODE);
        uriMatcher.addURI(AUTHORITY, METADATA + "/*", METADATA_CODE_FOR_SINGLE_PACK);
        uriMatcher.addURI(AUTHORITY, STICKERS + "/*", STICKERS_CODE);
        uriMatcher.addURI(AUTHORITY, STICKERS_ASSET + "/*/*", STICKERS_ASSET_CODE);
        return true;
    }

    @Override
    public Cursor query(
            Uri uri,
            String[] projection,
            String selection,
            String[] selectionArgs,
            String sortOrder
    ) {
        final int code = uriMatcher.match(uri);
        if (code == METADATA_CODE) {
            return getPackListCursor(uri, null);
        } else if (code == METADATA_CODE_FOR_SINGLE_PACK) {
            return getPackListCursor(uri, uri.getLastPathSegment());
        } else if (code == STICKERS_CODE) {
            return getStickersCursor(uri, uri.getLastPathSegment());
        }
        throw new IllegalArgumentException("Unknown URI: " + uri);
    }

    @Override
    public AssetFileDescriptor openAssetFile(Uri uri, String mode) throws FileNotFoundException {
        if (uriMatcher.match(uri) != STICKERS_ASSET_CODE) {
            throw new FileNotFoundException("Unsupported asset URI: " + uri);
        }
        List<String> segments = uri.getPathSegments();
        if (segments == null || segments.size() != 3) {
            throw new FileNotFoundException("Invalid asset URI path: " + uri);
        }

        String packId = segments.get(1);
        String fileName = segments.get(2);
        if (!isSafeSegment(packId) || !isSafeSegment(fileName)) {
            throw new FileNotFoundException("Unsafe path segment in URI: " + uri);
        }

        Context ctx = getContext();
        if (ctx == null) {
            throw new FileNotFoundException("Provider context unavailable");
        }

        File packsRoot = new File(ctx.getFilesDir(), "packs");
        File assetFile = new File(new File(packsRoot, packId), fileName);

        try {
            String rootCanonical = packsRoot.getCanonicalPath() + File.separator;
            String assetCanonical = assetFile.getCanonicalPath();
            if (!assetCanonical.startsWith(rootCanonical)) {
                throw new FileNotFoundException("Path traversal blocked: " + uri);
            }
        } catch (IOException e) {
            throw new FileNotFoundException("Failed to resolve asset path: " + e.getMessage());
        }

        if (!assetFile.isFile()) {
            throw new FileNotFoundException("Sticker asset not found: " + assetFile.getName());
        }

        ParcelFileDescriptor pfd =
                ParcelFileDescriptor.open(assetFile, ParcelFileDescriptor.MODE_READ_ONLY);
        return new AssetFileDescriptor(pfd, 0, AssetFileDescriptor.UNKNOWN_LENGTH);
    }

    @Override
    public String getType(Uri uri) {
        switch (uriMatcher.match(uri)) {
            case METADATA_CODE:
                return "vnd.android.cursor.dir/vnd." + AUTHORITY + "." + METADATA;
            case METADATA_CODE_FOR_SINGLE_PACK:
                return "vnd.android.cursor.item/vnd." + AUTHORITY + "." + METADATA;
            case STICKERS_CODE:
                return "vnd.android.cursor.dir/vnd." + AUTHORITY + "." + STICKERS;
            case STICKERS_ASSET_CODE:
                String last = uri.getLastPathSegment();
                if (last != null && last.toLowerCase().endsWith(".png")) {
                    return "image/png";
                }
                return "image/webp";
            default:
                throw new IllegalArgumentException("Unknown URI: " + uri);
        }
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException("StickerContentProvider is read-only");
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("StickerContentProvider is read-only");
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("StickerContentProvider is read-only");
    }

    private Cursor getPackListCursor(Uri uri, String filterPackId) {
        MatrixCursor cursor = new MatrixCursor(new String[]{
                STICKER_PACK_IDENTIFIER_IN_QUERY,
                STICKER_PACK_NAME_IN_QUERY,
                STICKER_PACK_PUBLISHER_IN_QUERY,
                STICKER_PACK_ICON_IN_QUERY,
                ANDROID_APP_DOWNLOAD_LINK_IN_QUERY,
                IOS_APP_DOWNLOAD_LINK_IN_QUERY,
                PUBLISHER_EMAIL,
                PUBLISHER_WEBSITE,
                PRIVACY_POLICY_WEBSITE,
                LICENSE_AGREEMENT_WEBSITE,
                IMAGE_DATA_VERSION,
                AVOID_CACHE,
                ANIMATED_STICKER_PACK
        });

        JSONArray packs = readPacksArray();
        for (int i = 0; i < packs.length(); i++) {
            JSONObject pack = packs.optJSONObject(i);
            if (pack == null) {
                continue;
            }
            String id = pack.optString("identifier", "");
            if (filterPackId != null && !filterPackId.equals(id)) {
                continue;
            }
            // Only expose packs that meet WhatsApp's minimum 3-sticker rule
            JSONArray stickers = pack.optJSONArray("stickers");
            if (stickers == null || stickers.length() < 3) {
                continue;
            }

            cursor.addRow(new Object[]{
                    id,
                    pack.optString("name", ""),
                    pack.optString("publisher", ""),
                    pack.optString("tray_image_file", "tray.png"),
                    pack.optString("android_play_store_link", ""),
                    pack.optString("ios_app_download_link", ""),
                    pack.optString("publisher_email", ""),
                    pack.optString("publisher_website", ""),
                    pack.optString("privacy_policy_website", ""),
                    pack.optString("license_agreement_website", ""),
                    pack.optString("image_data_version", "1"),
                    pack.optBoolean("avoid_cache", false) ? 1 : 0,
                    pack.optBoolean("animated_sticker_pack", false) ? 1 : 0
            });
        }

        Context ctx = getContext();
        if (ctx != null) {
            cursor.setNotificationUri(ctx.getContentResolver(), uri);
        }
        return cursor;
    }

    private Cursor getStickersCursor(Uri uri, String packId) {
        MatrixCursor cursor = new MatrixCursor(new String[]{
                STICKER_FILE_NAME_IN_QUERY,
                STICKER_FILE_EMOJI_IN_QUERY,
                STICKER_FILE_ACCESSIBILITY_TEXT_IN_QUERY
        });

        if (packId != null) {
            JSONArray packs = readPacksArray();
            for (int i = 0; i < packs.length(); i++) {
                JSONObject pack = packs.optJSONObject(i);
                if (pack == null || !packId.equals(pack.optString("identifier", ""))) {
                    continue;
                }
                JSONArray stickers = pack.optJSONArray("stickers");
                if (stickers != null) {
                    for (int j = 0; j < stickers.length(); j++) {
                        JSONObject sticker = stickers.optJSONObject(j);
                        if (sticker == null) {
                            continue;
                        }
                        String fileName = sticker.optString("image_file", "");
                        String emojisJoined = joinEmojis(sticker.optJSONArray("emojis"));
                        String accessibility = sticker.optString("accessibility_text", "");
                        cursor.addRow(new Object[]{fileName, emojisJoined, accessibility});
                    }
                }
                break;
            }
        }

        Context ctx = getContext();
        if (ctx != null) {
            cursor.setNotificationUri(ctx.getContentResolver(), uri);
        }
        return cursor;
    }

    private JSONArray readPacksArray() {
        Context ctx = getContext();
        if (ctx == null) {
            return new JSONArray();
        }
        File indexFile = new File(ctx.getFilesDir(), "packs.json");
        if (!indexFile.isFile()) {
            return new JSONArray();
        }
        try (FileInputStream fis = new FileInputStream(indexFile);
             ByteArrayOutputStream bos = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[8192];
            int read;
            while ((read = fis.read(buffer)) != -1) {
                bos.write(buffer, 0, read);
            }
            String content = new String(bos.toByteArray(), StandardCharsets.UTF_8);
            JSONObject root = new JSONObject(content);
            JSONArray packs = root.optJSONArray("packs");
            return packs != null ? packs : new JSONArray();
        } catch (IOException | JSONException e) {
            Log.e(TAG, "Failed to read packs.json", e);
            return new JSONArray();
        }
    }

    private static String joinEmojis(JSONArray emojis) {
        if (emojis == null || emojis.length() == 0) {
            return "";
        }
        List<String> list = new ArrayList<>();
        for (int i = 0; i < emojis.length(); i++) {
            String value = emojis.optString(i, "").trim();
            if (!value.isEmpty()) {
                list.add(value);
            }
        }
        return TextUtils.join(",", list);
    }

    private static boolean isSafeSegment(String segment) {
        return segment != null && SAFE_SEGMENT.matcher(segment).matches();
    }
}
