package at.aaron.mangareader

import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Sort
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.compositeOver
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

internal object Space { val small = 8.dp; val medium = 16.dp }
internal enum class ReadStatus(val label: String) { UNREAD("Ungelesen"), STARTED("Angefangen"), READ("Gelesen") }

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val accent = Color(0xFF77DBC8)
            val container = accent.copy(alpha = .16f).compositeOver(Color(0xFF192024))
            MaterialTheme(colorScheme = darkColorScheme(primary = accent, onPrimary = Color(0xFF162024),
                secondary = accent, primaryContainer = container, onPrimaryContainer = accent,
                background = Ink, surface = Color(0xFF192024), surfaceContainer = Color(0xFF192024),
                surfaceContainerHigh = Color(0xFF20292E), surfaceContainerHighest = Color(0xFF253035),
                surfaceVariant = Color(0xFF253035))) { ReaderApp(this) }
        }
    }
}

private data class Session(val profile: Profile, val disk: ReaderStorage, val cloud: Cloud)
private fun readable(e: Exception): String = when (e) {
    is org.json.JSONException -> "Der Anbieter hat unerwartete Daten zurückgegeben."
    is java.net.UnknownHostException, is java.net.ConnectException -> "Keine Verbindung. Offline-Kapitel bleiben verfügbar."
    is java.net.SocketTimeoutException -> "Die Verbindung hat zu lange gebraucht."
    is IllegalArgumentException -> e.message ?: "Bitte prüfe die Verbindungsdaten."
    else -> e.message?.takeIf { e is IllegalStateException || it.contains("HTTP ") || it.startsWith("Supabase:") }
        ?: "Aktion fehlgeschlagen. Bitte versuche es erneut."
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ReaderApp(activity: MainActivity) {
    val profileStore = remember { ProfileStore(activity) }
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var session by remember { mutableStateOf<Session?>(null) }
    var chapters by remember { mutableStateOf<List<Chapter>>(emptyList()) }
    var setting by rememberSaveable { mutableStateOf(false) }
    var busy by remember { mutableStateOf<String?>("Bibliothek öffnen …") }
    var setupError by remember { mutableStateOf<String?>(null) }
    var connectionError by remember { mutableStateOf<String?>(null) }
    var offlineRevision by remember { mutableIntStateOf(0) }
    var seriesId by rememberSaveable { mutableStateOf<String?>(null) }
    var query by rememberSaveable { mutableStateOf("") }
    var filter by rememberSaveable { mutableStateOf("Alle") }
    var sort by rememberSaveable { mutableIntStateOf(0) }
    var sortMenu by remember { mutableStateOf(false) }
    var editing by remember { mutableStateOf(false) }
    var selected by remember { mutableStateOf(setOf<String>()) }
    var more by remember { mutableStateOf<Chapter?>(null) }
    var confirmDelete by remember { mutableStateOf<List<Chapter>?>(null) }
    var opened by rememberSaveable { mutableStateOf<String?>(null) }
    var readingFiles by remember { mutableStateOf<List<File>>(emptyList()) }
    val disk = session?.disk
    fun feedback(message: String) { scope.launch { snack.currentSnackbarData?.dismiss(); snack.showSnackbar(message) } }
    suspend fun refresh(current: Session, updateOffline: Boolean = false) {
        try {
            val (snapshot, updates) = withContext(Dispatchers.IO) {
                val rows = current.cloud.catalog()
                val cached = runCatching { current.disk.cached() }.getOrNull()
                // Keep downloaded chapters available even if a newer revision is not yet downloaded.
                val fresh = (0 until rows.length()).map { Chapter.parse(rows.getJSONObject(it), current.cloud.owner) }
                val byId = fresh.associateBy { it.id }
                val offline = current.disk.offlineFiles()
                if (cached?.owner == current.cloud.owner) for (old in cached.chapters) {
                    if (old.id !in byId && current.disk.offlineFile(old, offline) != null) {
                        rows.put(org.json.JSONObject()
                            .put("owner_id", cached.owner).put("chapter_key", old.id).put("manga_key", old.seriesId)
                            .put("manga_title", old.series).put("chapter_label", old.title).put("chapter_number", old.number)
                            .put("pdf_sha256", old.hash).put("file_bytes", old.size).put("page_count", old.pages)
                            .put("b2_object_key", old.objectKey).put("updated_at", old.updated))
                    }
                }
                val updated = current.disk.update(current.cloud.owner, rows)
                val candidates = if (updateOffline && cached?.owner == current.cloud.owner) {
                    current.disk.offlineUpdates(fresh, offline)
                } else emptyList()
                updated to candidates
            }
            chapters = snapshot.chapters
            connectionError = null
            if (updateOffline) {
                var done = 0
                val failures = mutableListOf<String>()
                updates.forEachIndexed { index, chapter ->
                    busy = "Aktualisiere ${index + 1} von ${updates.size}: ${chapter.title}"
                    try {
                        withContext(Dispatchers.IO) { current.disk.download(current.cloud, chapter) }
                        done++
                    } catch (e: CancellationException) { throw e }
                    catch (e: Exception) { failures += readable(e) }
                    finally { offlineRevision++ }
                }
                if (failures.isNotEmpty())
                    connectionError = "$done PDFs aktualisiert, ${failures.size} fehlgeschlagen. Alte PDFs bleiben offline. ${failures.first()}"
                else if (done == 0) feedback("Katalog aktuell. Keine neuen Versionen deiner Offline-PDFs.")
                else feedback("Katalog und $done Offline-PDFs aktualisiert.")
            }
        } catch (e: CancellationException) { throw e }
        catch (e: Exception) { connectionError = readable(e) }
    }
    LaunchedEffect(Unit) {
        try {
            val result = withContext(Dispatchers.IO) { profileStore.read()?.let { Session(it, ReaderStorage(activity, it), Cloud(it)) } }
            session = result
            if (result != null) {
                chapters = withContext(Dispatchers.IO) { runCatching { result.disk.cached().chapters }.getOrDefault(emptyList()) }
                busy = null
                // Allow immediate offline reading; network refresh runs only on explicit tap after the cached catalog is shown.
                if (chapters.isEmpty()) { busy = "Katalog laden …"; refresh(result) }
            }
        } catch (e: CancellationException) { throw e }
        catch (e: Exception) { setupError = "Die gespeicherte Verbindung lässt sich nicht öffnen. Bitte neu einrichten." }
        finally { busy = null }
    }

    fun chaptersInSeries(id: String?) = chapters.filter { it.seriesId == id }
        .sortedWith(compareBy<Chapter> { it.number.toBigDecimalOrNull() == null }
            .thenBy { it.number.toBigDecimalOrNull() }.thenBy { it.title })
    val ordered = remember(chapters, seriesId) { chaptersInSeries(seriesId) }
    val offline = remember(disk, offlineRevision) { disk?.offlineFiles().orEmpty() }
    val playable = remember(chapters, disk, offline) { if (disk == null) emptyMap() else chapters.mapNotNull { c ->
        disk.offlineFile(c, offline)?.let { c.id to it }
    }.toMap() }
    fun cardFile(c: Chapter): File = playable[c.id] ?: disk!!.file(c)
    val byFile = remember(chapters, disk, playable) { if (disk == null) emptyMap() else chapters.associateBy(::cardFile) }
    fun open(chapter: Chapter) {
        if (disk == null) return
        val ordered = chaptersInSeries(chapter.seriesId)
        if (seriesId != chapter.seriesId) {
            seriesId = chapter.seriesId
            query = ""
            filter = "Alle"
        }
        val files = ordered.map { if (disk.downloaded(it)) disk.file(it) else cardFile(it) }
        val index = ordered.indexOfFirst { it.id == chapter.id }
        if (index < 0) return
        var start = index
        var end = index
        while (start > 0 && ordered[start - 1].id in playable) start--
        while (end + 1 < files.size && ordered[end + 1].id in playable) end++
        readingFiles = files.subList(start, end + 1).toList()
        opened = chapter.id
    }
    fun download(batch: List<Chapter>, thenOpen: Boolean = false) {
        val current = session ?: return
        if (busy != null || batch.isEmpty()) return
        busy = "Download wird vorbereitet …"
        scope.launch {
            var done = 0
            try {
                batch.forEachIndexed { index, chapter ->
                    busy = "Lade ${index + 1} von ${batch.size}: ${chapter.title}"
                    withContext(Dispatchers.IO) {
                        if (current.cloud.owner.isEmpty()) current.cloud.catalog()
                        if (!current.disk.downloaded(chapter)) current.disk.download(current.cloud, chapter)
                    }
                    done++
                    offlineRevision++
                }
                editing = false; selected = emptySet()
                if (thenOpen) open(batch.first()) else feedback("$done Kapitel offline verfügbar")
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { feedback(readable(e)) }
            finally { busy = null }
        }
    }

    val selectedChapter = chapters.firstOrNull { it.id == opened }
    val current = selectedChapter?.takeIf { it.id in playable }
    DisposableEffect(current != null) {
        val bars = WindowCompat.getInsetsController(activity.window, activity.window.decorView)
        if (current != null) {
            bars.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            bars.hide(WindowInsetsCompat.Type.systemBars())
            activity.window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
        onDispose {
            bars.show(WindowInsetsCompat.Type.systemBars())
            activity.window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
    }
    if (current != null && disk != null) {
        val initialFile = remember { playable.getValue(current.id) }
        val files = remember { readingFiles.ifEmpty { listOf(initialFile) } }
        ReaderScreen(files, initialFile, disk.page(current.id), chapterTitle = { byFile[it]?.title ?: "Kapitel" },
            onPosition = { file, page, total -> byFile[file]?.let {
                disk.savePage(it.id, page, total); opened = it.id; offlineRevision++
            } }, onClose = { opened = null })
        return
    }

    if (setting || (session == null && busy == null)) {
        ConnectionScreen(session?.profile, busy, setupError, canClose = session != null,
            onClose = { setting = false; setupError = null },
            onSave = { fields ->
                if (busy == null) {
                    busy = "Prüfe Supabase und Backblaze …"; setupError = null
                    scope.launch {
                        try {
                            val (result, snapshot) = withContext(Dispatchers.IO) {
                                val profile = Profile.from(fields)
                                val result = Session(profile, ReaderStorage(activity, profile), Cloud(profile))
                                val rows = result.cloud.catalog()
                                result.cloud.verifyReadKey()
                                val snapshot = result.disk.update(result.cloud.owner, rows)
                                profileStore.save(profile)
                                result to snapshot
                            }
                            session = result; chapters = snapshot.chapters; seriesId = null; opened = null
                            connectionError = null; setting = false; query = ""
                            feedback("Verbindung gespeichert")
                        } catch (e: CancellationException) { throw e }
                        catch (e: Exception) { setupError = readable(e) }
                        finally { busy = null }
                    }
                }
            })
        return
    }
    BackHandler(enabled = editing || seriesId != null) {
        if (editing) { editing = false; selected = emptySet() }
        else { seriesId = null; query = ""; filter = "Alle" }
    }
    val series = chapters.groupBy { it.seriesId }.values.sortedBy { it.first().series.lowercase() }
    val downloads = playable.keys
    val resume = disk?.resumeChapter(downloads)?.let { id -> chapters.firstOrNull { it.id == id } }
    val visible = ordered.filter {
        (it.title.contains(query, true) || it.number.contains(query, true)) && when (filter) {
            "Offline" -> it.id in downloads
            "Ungelesen" -> disk?.status(it.id) == ReadStatus.UNREAD
            "Gelesen" -> disk?.status(it.id) == ReadStatus.READ
            else -> true
        }
    }.let { when (sort) {
        1 -> it.reversed()
        2 -> it.sortedByDescending(Chapter::updated)
        3 -> it.sortedByDescending(Chapter::size)
        else -> it
    } }
    val seriesTitle = ordered.firstOrNull()?.series
    val inSeries = seriesId != null
    Scaffold(containerColor = Ink, snackbarHost = { SnackbarHost(snack) },
        topBar = { TopAppBar(
            title = { Column {
                Text("Universal Manga Reader", style = MaterialTheme.typography.labelSmall, color = AccentColor)
                Text(if (editing) "${selected.size} ausgewählt" else seriesTitle ?: "Deine Bibliothek", fontWeight = FontWeight.Bold,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
            } },
            navigationIcon = { if (editing || inSeries) IconButton(onClick = {
                if (editing) { editing = false; selected = emptySet() } else { seriesId = null; query = ""; filter = "Alle" }
            }) { Icon(Icons.Rounded.Close, if (editing) "Auswahl beenden" else "Zur Bibliothek") } },
            actions = {
                if (editing) {
                    val pick = visible.filter { disk != null && cardFile(it).name in selected }
                    IconButton(enabled = busy == null, onClick = {
                        val all = visible.map { cardFile(it).name }.toSet()
                        selected = if (selected.containsAll(all)) emptySet() else all
                    }) { Icon(Icons.Rounded.SelectAll, "Alle auswählen") }
                    IconButton(enabled = busy == null && pick.any { it.id !in downloads }, onClick = { download(pick) }) {
                        Icon(Icons.Rounded.Download, "Auswahl herunterladen") }
                    IconButton(enabled = busy == null && pick.any { it.id in downloads }, onClick = {
                        confirmDelete = pick.filter { it.id in downloads }
                    }) { Icon(Icons.Rounded.DeleteOutline, "Lokale Downloads löschen") }
                } else {
                    if (inSeries) Box {
                        IconButton(onClick = { sortMenu = true }) { Icon(Icons.AutoMirrored.Rounded.Sort, "Sortieren") }
                        DropdownMenu(sortMenu, { sortMenu = false }) {
                            listOf("Kapitel aufsteigend", "Kapitel absteigend", "Zuletzt aktualisiert", "Größte zuerst").forEachIndexed { i, label ->
                                DropdownMenuItem(text = { Text(if (i == sort) "✓ $label" else label) },
                                    onClick = { sort = i; sortMenu = false })
                            }
                        }
                    }
                    IconButton(enabled = busy == null, onClick = { setting = true }) { Icon(Icons.Rounded.Settings, "Verbindung") }
                }
            }
        ) },
        floatingActionButton = { if (inSeries && !editing && visible.any { it.id !in downloads }) ExtendedFloatingActionButton(
            onClick = { editing = true }, icon = { Icon(Icons.Rounded.Download, null) }, text = { Text("Kapitel laden") }) }
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).padding(horizontal = Space.medium), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (!editing) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilledTonalButton(
                        onClick = { resume?.let(::open) }, enabled = busy == null && resume != null,
                        modifier = Modifier.weight(1f)
                    ) { Text("Weiter lesen") }
                    OutlinedButton(
                        onClick = {
                            session?.let { active ->
                                busy = "Katalog aktualisieren …"
                                scope.launch { try { refresh(active, updateOffline = true) } finally { busy = null } }
                            }
                        },
                        enabled = busy == null && session != null, modifier = Modifier.weight(1.35f)
                    ) { Text("Alle Manga aktualisieren") }
                }
            }
            busy?.let { LinearProgressIndicator(Modifier.fillMaxWidth()); Text(it, style = MaterialTheme.typography.labelMedium) }
            connectionError?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            OutlinedTextField(query, { query = it }, modifier = Modifier.fillMaxWidth(),
                placeholder = { Text(if (inSeries) "Kapitel suchen" else "Manga suchen") },
                leadingIcon = { Icon(Icons.Rounded.Search, null) }, shape = RoundedCornerShape(Space.medium), singleLine = true)
            if (inSeries && disk != null && seriesTitle != null) {
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("Alle", "Offline", "Ungelesen", "Gelesen").forEach { label ->
                        FilterChip(selected = filter == label, onClick = { filter = label; selected = emptySet() }, label = { Text(label) })
                    }
                }
                if (visible.isEmpty()) Text("Keine passenden Kapitel.")
                else ChapterGrid(visible.map(::cardFile), selected, editing, busy == null,
                    displayTitle = { byFile[it]?.title ?: "Kapitel" },
                    downloaded = { byFile[it]?.id in downloads }, size = { byFile[it]?.size ?: 0L },
                    savedPage = { byFile[it]?.let { c -> disk.page(c.id) } ?: 0 },
                    readStatus = { byFile[it]?.let { c -> disk.status(c.id) } ?: ReadStatus.UNREAD },
                    onOpen = { file -> byFile[file]?.let { if (it.id in downloads) open(it) else download(listOf(it), true) } },
                    onMore = { if (busy == null) more = byFile[it] }, onStartSelection = { editing = true }, onSelection = { selected = it })
            } else if (series.isEmpty() && busy == null) {
                Text("Noch keine Kapitel im Katalog. Lade in der Windows-App fertige PDFs hoch und aktualisiere danach hier.")
            } else {
                LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(series.filter { it.first().series.contains(query, true) }, key = { it.first().seriesId }) { group ->
                        val first = group.first()
                        Card(onClick = { seriesId = first.seriesId; query = ""; filter = "Alle" }, modifier = Modifier.fillMaxWidth()) {
                            Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                                Icon(Icons.Rounded.MenuBook, null, tint = AccentColor)
                                Column(Modifier.weight(1f)) {
                                    Text(first.series, style = MaterialTheme.typography.titleMedium)
                                    Text("${group.size} Kapitel · ${group.count { it.id in downloads }} offline", style = MaterialTheme.typography.bodySmall)
                                }
                                Icon(Icons.Rounded.ChevronRight, null)
                            }
                        }
                    }
                }
            }
        }
    }
    more?.let { chapter ->
        AlertDialog(onDismissRequest = { more = null }, title = { Text(chapter.title) },
            text = { Column {
                TextButton(onClick = {
                    more = null; if (chapter.id in downloads) open(chapter) else download(listOf(chapter))
                }) { Text(if (chapter.id in downloads) "Lesen" else "Herunterladen") }
                if (chapter.id in downloads) {
                    if (disk?.downloaded(chapter) == false) TextButton(onClick = { more = null; download(listOf(chapter)) }) { Text("Neuere PDF laden") }
                    TextButton(onClick = { more = null; confirmDelete = listOf(chapter) }) { Text("Lokale PDF löschen") }
                    TextButton(onClick = { disk?.reset(chapter.id); offlineRevision++; more = null }) { Text("Lesestand zurücksetzen") }
                }
            } }, confirmButton = { TextButton(onClick = { more = null }) { Text("Schließen") } })
    }
    confirmDelete?.let { batch ->
        AlertDialog(onDismissRequest = { confirmDelete = null }, title = { Text("Downloads entfernen?") },
            text = { Text("${batch.size} lokale PDF(s) werden gelöscht. Die Online-Kapitel bleiben erhalten.") },
            confirmButton = { TextButton(onClick = {
                confirmDelete = null; busy = "Downloads entfernen …"
                scope.launch {
                    try {
                        val count = withContext(Dispatchers.IO) { batch.count { disk?.delete(it) == true } }
                        offlineRevision++; editing = false; selected = emptySet()
                        feedback("$count von ${batch.size} lokalen PDFs gelöscht")
                    } finally { busy = null }
                }
            }) { Text("Löschen") } }, dismissButton = { TextButton(onClick = { confirmDelete = null }) { Text("Abbrechen") } })
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ConnectionScreen(profile: Profile?, busy: String?, error: String?, canClose: Boolean,
    onClose: () -> Unit, onSave: (List<String>) -> Unit) {
    val values = remember(profile) { mutableStateListOf<String>().apply { addAll(profile?.fields() ?: List(7) { "" }) } }
    val labels = listOf("Supabase-Projekt-URL", "Supabase Publishable Key", "E-Mail", "Supabase App-Passwort",
        "Backblaze-Bucket", "B2 Key ID", "B2 Application Key (Nur-Lese)")
    BackHandler { if (busy == null && canClose) onClose() }
    Scaffold(containerColor = Ink, topBar = {
        TopAppBar(title = { Text("Cloud-Verbindung") }, navigationIcon = {
            if (canClose) IconButton(onClick = onClose, enabled = busy == null) { Icon(Icons.Rounded.Close, "Schließen") }
        })
    }) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).imePadding().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Verwende denselben Supabase-App-Login wie unter Windows, aber einen eigenen B2-Schlüssel mit Nur-Lese-Zugriff.")
            labels.forEachIndexed { i, label ->
                val secret = i == 3 || i == 6
                OutlinedTextField(values[i], { values[i] = it }, label = { Text(label) },
                    singleLine = true, modifier = Modifier.fillMaxWidth(), enabled = busy == null,
                    visualTransformation = if (secret) PasswordVisualTransformation() else VisualTransformation.None,
                    keyboardOptions = KeyboardOptions(keyboardType = when (i) {
                        0 -> KeyboardType.Uri; 2 -> KeyboardType.Email; 3, 6 -> KeyboardType.Password; else -> KeyboardType.Ascii
                    }))
            }
            if (error != null) Text(error, color = MaterialTheme.colorScheme.error)
            if (busy != null) { LinearProgressIndicator(Modifier.fillMaxWidth()); Text(busy) }
            Button(onClick = { onSave(values.toList()) }, enabled = busy == null && values.all { it.isNotBlank() }) {
                Text("Prüfen und speichern")
            }
        }
    }
}
