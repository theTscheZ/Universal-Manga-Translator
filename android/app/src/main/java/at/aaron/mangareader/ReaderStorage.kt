package at.aaron.mangareader

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.AtomicFile
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

internal class ProfileStore(private val context: Context) {
    private val file = AtomicFile(File(context.noBackupFilesDir, "cloud-profile"))
    private val alias = "universal-manga-reader-cloud-v1"
    private fun key(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        return ks.getKey(alias, null) as? SecretKey ?: KeyGenerator.getInstance("AES", "AndroidKeyStore").run {
            init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256).build())
            generateKey()
        }
    }
    fun read(): Profile? {
        if (!file.baseFile.exists()) return null
        val row = JSONObject(String(file.readFully(), Charsets.UTF_8))
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, Base64.decode(row.getString("iv"), Base64.NO_WRAP)))
        val fields = JSONArray(String(cipher.doFinal(Base64.decode(row.getString("data"), Base64.NO_WRAP)), Charsets.UTF_8))
        return Profile.from((0 until fields.length()).map(fields::getString))
    }
    fun save(profile: Profile) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val row = JSONObject().put("iv", Base64.encodeToString(cipher.iv, Base64.NO_WRAP))
            .put("data", Base64.encodeToString(cipher.doFinal(JSONArray(profile.fields()).toString().toByteArray()), Base64.NO_WRAP))
        file.write(row)
    }
    fun clear() { file.delete() }
}

internal data class CatalogSnapshot(val owner: String, val chapters: List<Chapter>)
internal class ReaderStorage(context: Context, profile: Profile) {
    private val root = File(context.noBackupFilesDir, "manga/${profile.storageId}").apply { mkdirs() }
    private val prefs = context.getSharedPreferences("reader-${profile.storageId}", Context.MODE_PRIVATE)
    private val index = AtomicFile(File(root, "catalog.json"))
    fun cached(): CatalogSnapshot {
        if (!index.baseFile.exists()) return CatalogSnapshot("", emptyList())
        val row = JSONObject(String(index.readFully(), Charsets.UTF_8))
        return decode(row.getString("owner"), row.getJSONArray("chapters"))
    }
    fun update(owner: String, rows: JSONArray): CatalogSnapshot {
        val result = decode(owner, rows)
        index.write(JSONObject().put("owner", owner).put("chapters", rows))
        return result
    }
    private fun decode(owner: String, rows: JSONArray): CatalogSnapshot = CatalogSnapshot(owner,
        (0 until rows.length()).map { Chapter.parse(rows.getJSONObject(it), owner) })
    fun file(chapter: Chapter): File = File(root, chapter.filename)
    fun downloaded(chapter: Chapter) = file(chapter).let { it.isFile && it.length() == chapter.size }
    // Older verified downloads stay readable until the new PDF is downloaded successfully.
    fun offlineFiles(): Map<String, File> = root.listFiles().orEmpty().filter {
        it.isFile && it.length() >= 5 && it.name.matches(Regex("[0-9a-f]{64}-[0-9a-f]{64}[.]pdf"))
    }.sortedBy { it.lastModified() }.associateBy { it.name.substringBefore('-') }
    fun offlineFile(chapter: Chapter, files: Map<String, File>) =
        if (downloaded(chapter)) file(chapter) else files[chapter.id]?.takeUnless { it == file(chapter) }
    fun download(cloud: Cloud, chapter: Chapter) {
        cloud.download(chapter, file(chapter))
        root.listFiles()?.filter { it.name.startsWith("${chapter.id}-") && it.name.endsWith(".pdf") &&
            it.name != chapter.filename }?.forEach { it.delete() }
    }
    fun delete(chapter: Chapter): Boolean {
        val files = root.listFiles()?.filter { it.isFile && it.name.startsWith("${chapter.id}-") && it.name.endsWith(".pdf") }.orEmpty()
        return files.isNotEmpty() && files.map { it.delete() }.all { it }
    }
    fun offlineUpdates(fresh: List<Chapter>, files: Map<String, File>) =
        fresh.filter { !downloaded(it) && offlineFile(it, files) != null }

    fun resumeChapter(available: Set<String>): String? {
        val tracked = available.mapNotNull { id ->
            prefs.getLong("opened-$id", 0L).takeIf { it > 0L }?.let { id to it }
        }.maxByOrNull { it.second }?.first
        // Version 0.1.0 stored page numbers but not a cross-series reading order.
        return tracked ?: available.filter { prefs.contains("page-$it") }.singleOrNull()
    }

    fun page(id: String) = prefs.getInt("page-$id", 0)
    fun status(id: String): ReadStatus = when {
        prefs.getBoolean("read-$id", false) -> ReadStatus.READ
        prefs.contains("page-$id") -> ReadStatus.STARTED
        else -> ReadStatus.UNREAD
    }
    fun savePage(id: String, page: Int, pages: Int) {
        val sequence = prefs.getLong("reading-sequence", 0L) + 1L
        val e = prefs.edit().putInt("page-$id", page)
            .putLong("reading-sequence", sequence).putLong("opened-$id", sequence)
        if (page + 1 >= pages) e.putBoolean("read-$id", true)
        e.apply()
    }
    fun reset(id: String) { prefs.edit().remove("page-$id").remove("read-$id").remove("opened-$id").apply() }
}
private fun AtomicFile.write(row: JSONObject) {
    val output = startWrite()
    try { output.write(row.toString().toByteArray()); finishWrite(output) }
    catch (e: Exception) { failWrite(output); throw e }
}
