package at.aaron.mangareader

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class ReaderStorageTest {
    private val context = ApplicationProvider.getApplicationContext<Context>()
    private val profile = Profile("https://test.supabase.co", "sb_publishable_test",
        "test@example.com", "dummy", "reader-test", "dummy", "dummy")
    private val disk = ReaderStorage(context, profile)

    @Test fun mostRecentPlayableChapterAndPageSurviveReopeningStorage() {
        val older = "a".repeat(64)
        val newer = "b".repeat(64)
        disk.savePage(older, 3, 10)
        disk.savePage(newer, 0, 10)
        val reopened = ReaderStorage(context, profile)
        assertEquals(newer, reopened.resumeChapter(setOf(older, newer)))
        assertEquals(0, reopened.page(newer))
        assertEquals(older, reopened.resumeChapter(setOf(older)))
        assertEquals(3, reopened.page(older))
        reopened.reset(newer)
        assertEquals(older, disk.resumeChapter(setOf(older, newer)))
    }

    @Test fun legacyBookmarksContinueOnlyWhenUnambiguous() {
        val prefs = context.getSharedPreferences("reader-${profile.storageId}", Context.MODE_PRIVATE)
        val a = "a".repeat(64)
        val b = "b".repeat(64)
        prefs.edit().putInt("page-$a", 3).apply()
        assertEquals(a, disk.resumeChapter(setOf(a, b)))
        prefs.edit().putInt("page-$b", 7).apply()
        assertNull(disk.resumeChapter(setOf(a, b)))
    }

    @Test fun bulkUpdateTargetsOnlyChangedOfflineFilesAcrossSeries() {
        fun chapter(id: Char, hash: Char, series: Char) =
            Chapter("$id".repeat(64), "$series".repeat(64), "Manga $series", "Kapitel 1", "1",
                "$hash".repeat(64), 8, 10, "", "")
        val oldA = chapter('a', '1', 'e')
        val oldB = chapter('b', '1', 'f')
        val current = chapter('c', '2', 'f')
        val notSaved = chapter('d', '2', 'e')
        for (c in listOf(oldA, oldB, current)) disk.file(c).writeText("%PDF-123")
        val newA = oldA.copy(hash = "2".repeat(64))
        val newB = oldB.copy(hash = "3".repeat(64))
        val offline = disk.offlineFiles()
        assertEquals(listOf(newA, newB), disk.offlineUpdates(listOf(newA, current, newB, notSaved), offline))
        assertEquals(disk.file(oldA), disk.offlineFile(newA, offline))
        assertEquals(disk.file(oldB), disk.offlineFile(newB, offline))
        assertFalse(disk.file(newA).exists())
        assertFalse(disk.file(notSaved).exists())
    }
}
