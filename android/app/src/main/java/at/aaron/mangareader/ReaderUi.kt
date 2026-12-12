package at.aaron.mangareader

import android.graphics.Bitmap
import android.graphics.Color as AndroidColor
import android.graphics.pdf.PdfRenderer
import android.os.Bundle
import android.os.ParcelFileDescriptor
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.*
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.listSaver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.onLongClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File


internal val Ink = Color(0xFF101416)
internal val AccentColor: Color @Composable get() = MaterialTheme.colorScheme.primary

@Composable
internal fun PdfCard(file: File, savedPage: Int, readStatus: ReadStatus, onOpen: () -> Unit, onMore: () -> Unit,
    displayTitle: String, downloaded: Boolean, size: Long, editing: Boolean = false, isSelected: Boolean = false, onLongPress: () -> Unit = {}) {
    val cover by produceState<Bitmap?>(null, file.path, downloaded) {
        if (!downloaded) { value = null; return@produceState }
        value = withContext(Dispatchers.IO) { runCatching {
            ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY).use { fd -> PdfRenderer(fd).use { pdf ->
                pdf.openPage(0).use { page ->
                    val height = (180f * page.height / page.width).toInt().coerceIn(1, 320)
                    Bitmap.createBitmap(180, height, Bitmap.Config.ARGB_8888).also {
                        it.eraseColor(AndroidColor.WHITE); page.render(it, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                    }
                }
            } }
        }.getOrNull() }
    }
    Card(shape = RoundedCornerShape(Space.medium),
        border = if (isSelected) BorderStroke(2.dp, AccentColor) else null,
        modifier = Modifier.semantics(mergeDescendants = true) {
            role = if (editing) Role.Checkbox else Role.Button
            if (editing) selected = isSelected
            onClick(if (editing) "Auswahl ändern" else "Kapitel öffnen") { onOpen(); true }
            onLongClick("Kapitel auswählen") { onLongPress(); true }
        }) {
        Box(Modifier.fillMaxWidth().height(174.dp).background(Color(0xFF273338)), contentAlignment = Alignment.Center) {
            cover?.let { Image(it.asImageBitmap(), null, contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize()) }
                ?: Icon(if (downloaded) Icons.Rounded.PictureAsPdf else Icons.Rounded.CloudDownload, null, tint = AccentColor, modifier = Modifier.size(40.dp))
            if (editing) {
                if (isSelected) Box(Modifier.fillMaxSize().background(AccentColor.copy(alpha = .18f)))
                Surface(Modifier.align(Alignment.TopEnd).padding(8.dp), shape = RoundedCornerShape(50),
                    color = Ink.copy(alpha = .9f)) {
                    Icon(if (isSelected) Icons.Rounded.CheckCircle else Icons.Rounded.RadioButtonUnchecked,
                        if (isSelected) "Ausgewählt" else "Nicht ausgewählt", tint = AccentColor,
                        modifier = Modifier.padding(4.dp).size(24.dp))
                }
            }
            if (savedPage > 0) Surface(Modifier.align(Alignment.BottomStart).padding(8.dp), shape = RoundedCornerShape(8.dp), color = Ink.copy(alpha = .9f)) {
                Text(if (readStatus == ReadStatus.READ) "Gelesen" else "Seite ${savedPage + 1}", Modifier.padding(horizontal = 8.dp, vertical = 4.dp), style = MaterialTheme.typography.labelSmall)
            }
        }
        Row(Modifier.padding(start = 12.dp, top = 4.dp, bottom = Space.small), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(displayTitle, maxLines = 2, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.labelLarge)
                Text((if (downloaded) readStatus.label else "Online") + " · " + String.format(java.util.Locale.GERMAN, "%.1f MB", size / 1048576.0), style = MaterialTheme.typography.labelSmall, color = AccentColor)
            }
            if (!editing) IconButton(onClick = onMore) { Icon(Icons.Rounded.MoreVert, "Aktionen für $displayTitle") }
            else Spacer(Modifier.width(48.dp).height(48.dp))
        }
    }
}

@Composable
internal fun ReaderScreen(files: List<File>, initial: File, initialPage: Int, chapterTitle: (File) -> String, onPosition: (File, Int, Int) -> Unit, onClose: () -> Unit) {
    val readerSnack = remember { SnackbarHostState() }
    var chrome by rememberSaveable { mutableStateOf(false) }
    var title by remember { mutableStateOf(chapterTitle(initial)) }
    var page by remember { mutableIntStateOf(initialPage) }
    var count by remember { mutableIntStateOf(1) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var boundary by remember { mutableStateOf<String?>(null) }
    var view by remember { mutableStateOf<MangaPageView?>(null) }
    var jump by remember { mutableStateOf(false) }
    var pageInput by remember { mutableStateOf("") }
    val currentPosition by rememberUpdatedState(onPosition)
    BackHandler { if (chrome) chrome = false else onClose() }
    Box(Modifier.fillMaxSize().background(Color.Black)) {
        AndroidView(factory = { context ->
            MangaPageView(context).apply {
                onTap = { chrome = !chrome }
                this.onPosition = { file, p, total -> title = chapterTitle(file); page = p; count = total; currentPosition(file, p, total) }
                onLoading = { loading = it }; onError = { error = it }; onBoundary = { boundary = it }
                view = this; open(files, initial, initialPage)
            }
        }, modifier = Modifier.fillMaxSize())
        if (loading) CircularProgressIndicator(Modifier.align(Alignment.Center))
        if (chrome) {
            Box(Modifier.fillMaxWidth().background(Ink.copy(alpha = .94f)).statusBarsPadding()
                .align(Alignment.TopCenter).padding(8.dp).heightIn(min = 48.dp)) {
                Text(title, modifier = Modifier.align(Alignment.Center).padding(horizontal = 56.dp),
                    color = MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.labelLarge,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
                IconButton(onClick = onClose, modifier = Modifier.align(Alignment.CenterEnd)) {
                    Icon(Icons.Rounded.Close, "Reader schließen")
                }
            }
            Column(Modifier.fillMaxWidth().align(Alignment.BottomCenter).background(Ink.copy(alpha = .94f)).navigationBarsPadding().padding(16.dp)) {
                Text("Pinch oder Doppeltippen zum Zoomen. Tippen blendet die Leisten aus.", style = MaterialTheme.typography.bodySmall)
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                    IconButton(onClick = { view?.turn(true) }, enabled = !loading) { Icon(Icons.AutoMirrored.Rounded.ArrowBack, "Nächste Seite") }
                    TextButton(onClick = { pageInput = (page + 1).toString(); jump = true }, enabled = !loading) { Text("${page + 1} / $count") }
                    IconButton(onClick = { view?.turn(false) }, enabled = !loading) { Icon(Icons.AutoMirrored.Rounded.ArrowForward, "Vorherige Seite") }
                }
            }
        }
        SnackbarHost(readerSnack, Modifier.align(Alignment.BottomCenter).navigationBarsPadding()
            .padding(bottom = if (chrome) 140.dp else 16.dp))
    }
    if (jump) AlertDialog(onDismissRequest = { jump = false }, title = { Text("Zu Seite springen") },
        text = { OutlinedTextField(pageInput, { pageInput = it.filter(Char::isDigit).take(6) }, label = { Text("Seite (1–$count)") },
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), singleLine = true) },
        confirmButton = { TextButton(enabled = (pageInput.toIntOrNull() ?: 0) in 1..count, onClick = {
            view?.jumpToPage(pageInput.toInt() - 1); jump = false
        }) { Text("Öffnen") } }, dismissButton = { TextButton(onClick = { jump = false }) { Text("Abbrechen") } })
    LaunchedEffect(error) {
        val text = error ?: return@LaunchedEffect
        chrome = true
        readerSnack.currentSnackbarData?.dismiss()
        val result = readerSnack.showSnackbar(text, actionLabel = "Nächstes PDF", withDismissAction = true,
            duration = SnackbarDuration.Short)
        error = null
        if (result == SnackbarResult.ActionPerformed) view?.skipChapter()
    }
    LaunchedEffect(boundary) {
        val text = boundary ?: return@LaunchedEffect
        readerSnack.currentSnackbarData?.dismiss()
        readerSnack.showSnackbar(text, withDismissAction = true, duration = SnackbarDuration.Short)
        boundary = null
    }
}
