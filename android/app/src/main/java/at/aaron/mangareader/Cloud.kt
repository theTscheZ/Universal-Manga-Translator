package at.aaron.mangareader

import okhttp3.*
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

internal fun ByteArray.hex() = joinToString("") { "%02x".format(it.toInt() and 255) }
internal fun String.sha256() = MessageDigest.getInstance("SHA-256").digest(toByteArray()).hex()
private val sha = Regex("[0-9a-f]{64}")
private val uid = Regex("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
private val safeName = Regex("[a-zA-Z0-9-]+")

internal class Profile(val origin: String, val publicKey: String, val email: String, val password: String,
    val bucket: String, val keyId: String, val readKey: String) {
    val endpoint: HttpUrl = origin.trim().toHttpUrl().also {
        require(it.scheme == "https" && it.port == 443 && it.host.matches(Regex("[a-z0-9-]+[.]supabase[.]co")) &&
            it.encodedPath == "/" && it.query == null && it.fragment == null && it.username.isEmpty() && it.password.isEmpty()) {
            "Eine HTTPS-Projekt-URL von Supabase eingeben."
        }
        require(publicKey.matches(Regex("sb_publishable_[a-zA-Z0-9_-]+")) && email.contains('@') && password.isNotBlank() &&
            bucket.matches(safeName) && keyId.isNotBlank() && readKey.isNotBlank()) { "Bitte alle Verbindungsfelder ausfüllen." }
    }
    val storageId = (endpoint.host + "\n" + email.lowercase() + "\n" + bucket).sha256()
    fun fields() = listOf(origin, publicKey, email, password, bucket, keyId, readKey)
    companion object {
        fun from(fields: List<String>) = Profile(fields[0].trim(), fields[1].trim(), fields[2].trim(),
            fields[3], fields[4].trim(), fields[5].trim(), fields[6].trim())
    }
}

internal data class Chapter(val id: String, val seriesId: String, val series: String, val title: String, val number: String,
    val hash: String, val size: Long, val pages: Int, val objectKey: String, val updated: String) {
    val filename get() = "$id-$hash.pdf"
    companion object {
        fun parse(row: JSONObject, owner: String): Chapter {
            val id = row.getString("chapter_key")
            val series = row.getString("manga_key")
            val hash = row.getString("pdf_sha256")
            val objectKey = row.getString("b2_object_key")
            val size = row.getLong("file_bytes")
            val pages = row.getInt("page_count")
            require(owner.matches(uid) && owner == row.getString("owner_id") && id.matches(sha) && series.matches(sha) &&
                hash.matches(sha) && objectKey == "manga/$owner/$id/$hash.pdf" && size in 1..(512L * 1024 * 1024) && pages > 0) {
                "Ungültiger Eintrag im Online-Katalog."
            }
            return Chapter(id, series, row.getString("manga_title"), row.getString("chapter_label"),
                row.optString("chapter_number"), hash, size, pages, objectKey, row.optString("updated_at"))
        }
    }
}

internal class Cloud(private val profile: Profile, private val http: OkHttpClient = client) {
    private var access: String? = null
    var owner: String = ""
        private set
    private var b2: Pair<HttpUrl, String>? = null
    private var prefix = ""
    private fun get(request: Request, label: String): String = http.newCall(request).execute().use {
        if (!it.isSuccessful) throw HttpFailure(label, it.code)
        it.body?.string() ?: throw IOException("$label: Leere Antwort.")
    }
    private fun authenticate() {
        val body = JSONObject().put("email", profile.email).put("password", profile.password)
        val url = profile.endpoint.newBuilder().addPathSegments("auth/v1/token").addQueryParameter("grant_type", "password").build()
        val r = JSONObject(get(Request.Builder().url(url).header("apikey", profile.publicKey)
            .post(body.toString().toRequestBody(json)).build(), "Supabase-Anmeldung"))
        val id = r.getJSONObject("user").getString("id")
        require(id.matches(uid) && (owner.isEmpty() || owner == id)) { "Supabase-Konto konnte nicht bestätigt werden." }
        owner = id
        access = r.getString("access_token")
    }
    fun catalog(): JSONArray {
        if (access == null) authenticate()
        val result = JSONArray()
        var start = 0
        while (true) {
            fun request(): JSONArray {
                val url = profile.endpoint.newBuilder().addPathSegments("rest/v1/manga_catalog_chapters")
                    .addQueryParameter("select", "owner_id,chapter_key,manga_key,manga_title,chapter_label,chapter_number,pdf_sha256,file_bytes,page_count,b2_object_key,updated_at")
                    .addQueryParameter("owner_id", "eq.$owner").addQueryParameter("order", "chapter_key.asc")
                    .addQueryParameter("limit", "500").addQueryParameter("offset", start.toString()).build()
                return JSONArray(get(Request.Builder().url(url).header("apikey", profile.publicKey)
                    .header("Authorization", "Bearer $access").build(), "Manga-Katalog"))
            }
            val rows = try { request() } catch (e: HttpFailure) {
                if (e.code != 401) throw e
                authenticate(); request()
            }
            for (i in 0 until rows.length()) {
                Chapter.parse(rows.getJSONObject(i), owner)
                result.put(rows.getJSONObject(i))
            }
            if (rows.length() < 500) return result
            start += 500
            require(start <= 100_000) { "Der Katalog ist zu groß." }
        }
    }
    fun verifyReadKey() {
        val r = JSONObject(get(Request.Builder().url("https://api.backblazeb2.com/b2api/v4/b2_authorize_account")
            .header("Authorization", Credentials.basic(profile.keyId, profile.readKey)).build(), "Backblaze-Anmeldung"))
        val storage = r.getJSONObject("apiInfo").getJSONObject("storageApi")
        val allowed = storage.getJSONObject("allowed")
        val buckets = allowed.getJSONArray("buckets")
        val caps = allowed.getJSONArray("capabilities").let { arr -> (0 until arr.length()).map(arr::getString) }
        require(buckets.length() == 1 && buckets.getJSONObject(0).optString("name") == profile.bucket &&
            "readFiles" in caps && caps.none { it.startsWith("write") || it.startsWith("delete") }) {
            "Für Android einen Nur-Lese-Schlüssel verwenden, der auf diesen Bucket beschränkt ist."
        }
        prefix = allowed.optString("namePrefix", "").let { if (allowed.isNull("namePrefix")) "" else it }
        require(("manga/$owner/").startsWith(prefix)) { "Der B2-Schlüssel erlaubt nicht den Manga-Ordner dieses Kontos." }
        val url = storage.getString("downloadUrl").toHttpUrl()
        require(url.scheme == "https" && url.port == 443 && url.host.endsWith(".backblazeb2.com") &&
            url.encodedPath == "/" && url.query == null && url.fragment == null &&
            url.username.isEmpty() && url.password.isEmpty()) { "Ungültige Backblaze-Downloadadresse." }
        b2 = url to r.getString("authorizationToken")
    }
    fun download(chapter: Chapter, destination: File) {
        require(owner.matches(uid) && chapter.objectKey == "manga/$owner/${chapter.id}/${chapter.hash}.pdf")
        if (b2 == null) verifyReadKey()
        fun request(): Response {
            val (base, token) = b2 ?: error("Backblaze-Anmeldung fehlt.")
            require(chapter.objectKey.startsWith(prefix))
            val url = base.newBuilder().addPathSegment("file").addPathSegment(profile.bucket)
            chapter.objectKey.split('/').forEach { url.addPathSegment(it) }
            return http.newCall(Request.Builder().url(url.build()).header("Authorization", token).build()).execute()
        }
        var response = request()
        if (response.code == 401) { response.close(); verifyReadKey(); response = request() }
        val temp = File.createTempFile(".download-", ".part", destination.parentFile)
        try {
            response.use { r ->
                if (!r.isSuccessful) throw HttpFailure("PDF-Download", r.code)
                val body = r.body ?: error("Leere PDF-Antwort.")
                val digest = MessageDigest.getInstance("SHA-256")
                var size = 0L
                body.byteStream().use { input -> temp.outputStream().use { output ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        size += count
                        require(size <= chapter.size) { "Die PDF ist größer als im Katalog angegeben." }
                        digest.update(buffer, 0, count); output.write(buffer, 0, count)
                    }
                } }
                require(size == chapter.size && digest.digest().hex() == chapter.hash) { "Die PDF hat die Prüfsumme nicht bestanden." }
                require(temp.inputStream().use { String(it.readNBytesCompat(5), Charsets.US_ASCII) } == "%PDF-") { "Die Datei ist keine PDF." }
                check(temp.renameTo(destination)) { "Die PDF konnte nicht gespeichert werden." }
            }
        } finally { response.close(); temp.delete() }
    }
    companion object {
        private val json = "application/json".toMediaType()
        private val client = OkHttpClient.Builder().followRedirects(false).followSslRedirects(false)
            .connectTimeout(15, TimeUnit.SECONDS).readTimeout(45, TimeUnit.SECONDS).build()
    }
}
private class HttpFailure(label: String, val code: Int) : IOException(
    if (label == "Supabase-Anmeldung" && code in listOf(400, 401)) "Supabase: E-Mail oder App-Passwort stimmt nicht."
    else "$label fehlgeschlagen (HTTP $code).")
private fun java.io.InputStream.readNBytesCompat(count: Int): ByteArray =
    ByteArray(count).also { java.io.DataInputStream(this).readFully(it) }
