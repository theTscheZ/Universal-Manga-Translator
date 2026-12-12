package at.aaron.mangareader

import okhttp3.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody.Companion.toResponseBody
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class ReaderCloudTest {
    @get:Rule val folder = TemporaryFolder()
    private val owner = "01234567-abcd-efab-0123-456789abcdef"
    private val pdf = "%PDF-1.7\nFake PDF test stream\n%%EOF\n"
    private val chapterId = "a".repeat(64)
    private val hash = pdf.sha256()
    private val objectKey = "manga/$owner/$chapterId/$hash.pdf"
    private fun profile() = Profile("https://example.supabase.co", "sb_publishable_fake", "test@example.com",
        "test-password", "test-bucket", "test-id", "read-only-secret")
    private fun row() = JSONObject().put("owner_id", owner).put("chapter_key", chapterId)
        .put("manga_key", "b".repeat(64)).put("manga_title", "Testmanga").put("chapter_label", "Kapitel 10.5")
        .put("chapter_number", "10.5").put("pdf_sha256", hash).put("file_bytes", pdf.toByteArray().size)
        .put("page_count", 1).put("b2_object_key", objectKey)
    private fun cloud(caps: List<String> = listOf("readFiles"), payload: String = pdf): Cloud {
        val auth = JSONObject().put("authorizationToken", "b2-token").put("apiInfo", JSONObject()
            .put("storageApi", JSONObject().put("downloadUrl", "https://f003.backblazeb2.com")
                .put("allowed", JSONObject().put("buckets", JSONArray().put(JSONObject().put("name", "test-bucket")))
                    .put("capabilities", JSONArray(caps)).put("namePrefix", "manga/"))))
        val client = OkHttpClient.Builder().addInterceptor { chain ->
            val q = chain.request()
            val body = when (q.url.host) {
                "example.supabase.co" -> {
                    assertEquals("sb_publishable_fake", q.header("apikey"))
                    if (q.url.encodedPath == "/auth/v1/token") {
                        assertEquals("password", q.url.queryParameter("grant_type"))
                        """{"access_token":"s-token","user":{"id":"$owner"}}"""
                    } else {
                        assertEquals("Bearer s-token", q.header("Authorization"))
                        assertEquals("eq.$owner", q.url.queryParameter("owner_id"))
                        JSONArray().put(row()).toString()
                    }
                }
                "api.backblazeb2.com" -> {
                    assertEquals(Credentials.basic("test-id", "read-only-secret"), q.header("Authorization"))
                    auth.toString()
                }
                "f003.backblazeb2.com" -> {
                    assertEquals("/file/test-bucket/$objectKey", q.url.encodedPath)
                    assertEquals("b2-token", q.header("Authorization"))
                    assertNull(q.header("apikey"))
                    payload
                }
                else -> error("Unexpected network target")
            }
            Response.Builder().request(q).protocol(Protocol.HTTP_1_1).code(200).message("OK")
                .body(body.toResponseBody("application/octet-stream".toMediaType())).build()
        }.build()
        return Cloud(profile(), client)
    }
    @Test fun privateCatalogAndVerifiedDownload() {
        val client = cloud()
        val rows = client.catalog()
        client.verifyReadKey()
        val chapter = Chapter.parse(rows.getJSONObject(0), client.owner)
        val file = folder.root.resolve(chapter.filename)
        client.download(chapter, file)
        assertEquals(pdf, file.readText())
        assertEquals(listOf(chapter.filename), folder.root.list().toList())
    }
    @Test fun corruptFileDoesNotReplaceAnyExistingDownload() {
        val client = cloud(payload = pdf.replace("Fake", "Lost"))
        val chapter = Chapter.parse(client.catalog().getJSONObject(0), client.owner)
        val file = folder.root.resolve(chapter.filename).apply { writeText("original") }
        assertThrows(IllegalArgumentException::class.java) { client.download(chapter, file) }
        assertEquals("original", file.readText())
        assertEquals(listOf(chapter.filename), folder.root.list().toList())
    }
    @Test fun rejectsWriteKeyAndCrossAccountRows() {
        val client = cloud(caps = listOf("readFiles", "writeFiles"))
        client.catalog()
        assertThrows(IllegalArgumentException::class.java) { client.verifyReadKey() }
        assertThrows(IllegalArgumentException::class.java) { Chapter.parse(row().put("b2_object_key", "../other.pdf"), owner) }
        assertThrows(IllegalArgumentException::class.java) { Chapter.parse(row(), "abcdef01-abcd-efab-0123-456789abcdef") }
    }
    @Test fun refusesUntrustedSupabaseHost() {
        assertThrows(IllegalArgumentException::class.java) {
            Profile("https://supabase.co.evil.example", "sb_publishable_fake", "test@example.com",
                "pw", "bucket", "id", "key")
        }
    }
}
