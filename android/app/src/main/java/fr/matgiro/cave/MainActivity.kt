package fr.matgiro.cave

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.app.DownloadManager
import android.content.ContentValues
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.os.Environment
import android.provider.MediaStore
import android.text.InputType
import android.view.View
import android.webkit.JavascriptInterface
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.TextView
import android.widget.Toast

/**
 * Affiche la cave (cave-manager, sur le CasaOS) dans une WebView, comme les applis Pronote et Rameur.
 * Deux adresses : « Local » (wifi de la maison) et « Tailscale » (à l'extérieur). Si celle du mode
 * choisi ne répond pas, l'appli essaie l'autre une fois. Rien d'autre n'est stocké sur le téléphone.
 */
class MainActivity : Activity() {

    private lateinit var web: WebView
    private val prefs by lazy { getSharedPreferences("cave", MODE_PRIVATE) }
    private var serverDialogOpen = false
    private var triedOther = false
    private var pageFailed = false
    private var fileCallback: ValueCallback<Array<Uri>>? = null
    private var photoUri: Uri? = null
    private val updater by lazy { Updater(this) }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = Color.parseColor("#541027")
        window.navigationBarColor = Color.parseColor("#FFFFFF")
        @Suppress("DEPRECATION")
        window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR

        web = WebView(this)
        web.setBackgroundColor(Color.parseColor("#FFFFFF"))
        setContentView(web)

        with(web.settings) {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
        }

        web.addJavascriptInterface(Bridge(), "CaveNative")

        web.webViewClient = object : WebViewClient() {
            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (request.isForMainFrame) {
                    pageFailed = true
                    runOnUiThread { onServerError(error.description.toString()) }
                }
            }

            override fun onPageStarted(view: WebView, url: String, favicon: android.graphics.Bitmap?) {
                pageFailed = false
            }

            // Page chargée sans erreur : le prochain échec pourra de nouveau essayer l'autre adresse
            override fun onPageFinished(view: WebView, url: String) {
                if (!pageFailed) triedOther = false
            }

            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val url = request.url
                val known = listOf(localUrl(), tailscaleUrl()).filter { it.isNotEmpty() }.map { Uri.parse(it).host }
                if (url.host in known) return false
                // Les autres sites s'ouvrent dans le navigateur : la page reste en place
                return try {
                    startActivity(Intent(Intent.ACTION_VIEW, url).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); true
                } catch (_: Exception) { false }
            }
        }

        web.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(
                view: WebView, callback: ValueCallback<Array<Uri>>, params: FileChooserParams
            ): Boolean {
                fileCallback?.onReceiveValue(null)
                fileCallback = callback
                return pickFile(params)
            }
        }

        // Export de la cave : enregistré dans Téléchargements
        web.setDownloadListener { url, _, disposition, mime, _ ->
            try {
                val name = URLUtil.guessFileName(url, disposition, mime)
                val request = DownloadManager.Request(Uri.parse(url))
                    .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                    .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name)
                (getSystemService(DOWNLOAD_SERVICE) as DownloadManager).enqueue(request)
                Toast.makeText(this, "Enregistrement dans Téléchargements…", Toast.LENGTH_SHORT).show()
            } catch (e: Exception) {
                Toast.makeText(this, "Téléchargement impossible : ${e.message}", Toast.LENGTH_LONG).show()
            }
        }

        if (localUrl().isEmpty() && tailscaleUrl().isEmpty()) askServer(null) else open()
        updater.check(manual = false)  // nouvelle version de l'APK ? (au plus toutes les 6 h)
    }

    // Pas de rechargement au retour : il effacerait le formulaire quand on revient de l'appareil photo.
    // La page relit la cave toute seule.
    override fun onRestart() {
        super.onRestart()
        updater.resumePendingInstall()
        updater.check(manual = false)
    }

    // Retour : page précédente, sinon on met l'appli en arrière-plan sans la fermer
    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (web.canGoBack()) web.goBack() else moveTaskToBack(true)
    }

    // ---------- photos et fichiers ----------

    /** « Prendre une photo » ouvre l'appareil photo ; sinon, le sélecteur de fichiers du téléphone. */
    private fun pickFile(params: WebChromeClient.FileChooserParams): Boolean {
        try {
            if (params.isCaptureEnabled) {
                val uri = contentResolver.insert(
                    MediaStore.Images.Media.EXTERNAL_CONTENT_URI,
                    ContentValues().apply { put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg") }
                )
                photoUri = uri
                @Suppress("DEPRECATION")
                startActivityForResult(
                    Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, uri)
                        .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_READ_URI_PERMISSION),
                    REQUEST_PHOTO
                )
            } else {
                // Tous les types pour un .zip : certains téléphones le déclarent autrement
                val image = params.acceptTypes.any { it.startsWith("image/") }
                val intent = Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE)
                    .setType(if (image) "image/*" else "*/*")
                    .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, params.mode == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE)
                @Suppress("DEPRECATION")
                startActivityForResult(intent, REQUEST_FILE)
            }
        } catch (e: Exception) {
            Toast.makeText(this, "Impossible d'ouvrir : ${e.message}", Toast.LENGTH_LONG).show()
            finishPick(null)
        }
        return true
    }

    private fun finishPick(uris: Array<Uri>?) {
        // Photo annulée : on retire l'image vide créée dans la galerie
        if (uris == null) photoUri?.let { try { contentResolver.delete(it, null, null) } catch (_: Exception) {} }
        photoUri = null
        fileCallback?.onReceiveValue(uris)
        fileCallback = null
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
        val clip = data?.clipData
        when {
            requestCode != REQUEST_PHOTO && requestCode != REQUEST_FILE -> return
            resultCode != RESULT_OK -> finishPick(null)
            requestCode == REQUEST_PHOTO -> finishPick(photoUri?.let { arrayOf(it) })
            clip != null -> finishPick(Array(clip.itemCount) { clip.getItemAt(it).uri })
            else -> finishPick(data?.data?.let { arrayOf(it) })
        }
    }

    // ---------- adresses et mode ----------

    /** Garde seulement http(s)://hôte:port, sans chemin (l'appli s'ouvre toujours sur la cave). */
    private fun clean(raw: String): String {
        var url = raw.trim()
        if (url.isEmpty()) return ""
        if (!url.startsWith("http://") && !url.startsWith("https://")) url = "http://$url"
        val uri = Uri.parse(url)
        val host = uri.host ?: return ""
        val port = if (uri.port > 0) ":" + uri.port else ""
        return "${uri.scheme}://$host$port"
    }

    private fun localUrl(): String = prefs.getString("local", "") ?: ""
    private fun tailscaleUrl(): String = prefs.getString("tailscale", "") ?: ""
    private fun mode(): String {
        val m = prefs.getString("mode", "local") ?: "local"
        if (m == "tailscale" && tailscaleUrl().isEmpty()) return "local"
        if (m == "local" && localUrl().isEmpty() && tailscaleUrl().isNotEmpty()) return "tailscale"
        return m
    }

    private fun serverUrl(): String = if (mode() == "tailscale") tailscaleUrl() else localUrl()

    private fun open() {
        web.loadUrl(serverUrl() + "/")
    }

    private fun onServerError(description: String) {
        val other = if (mode() == "tailscale") "local" else "tailscale"
        val otherUrl = if (other == "tailscale") tailscaleUrl() else localUrl()
        if (!triedOther && otherUrl.isNotEmpty()) {
            triedOther = true
            prefs.edit().putString("mode", other).apply()
            Toast.makeText(this, "Pas de réponse : essai en mode ${label(other)}…", Toast.LENGTH_SHORT).show()
            open()
            return
        }
        askServer("Le serveur ne répond pas ($description). Vérifie le wifi ou Tailscale, ou les adresses.")
    }

    private fun label(m: String) = if (m == "tailscale") "Tailscale" else "Local"

    // Pont pour les pages : bouton 🏠 Local / 🌐 Tailscale et ⚙ Réglages
    inner class Bridge {
        @JavascriptInterface fun changeServer() = runOnUiThread { askServer(null) }
        @JavascriptInterface fun serverUrl(): String = this@MainActivity.serverUrl()
        @JavascriptInterface fun mode(): String = this@MainActivity.mode()
        @JavascriptInterface fun appVersion(): String = updater.currentVersion().toString()
        @JavascriptInterface fun checkUpdate() = runOnUiThread { updater.check(manual = true) }
    }

    private fun askServer(message: String?) {
        if (serverDialogOpen) return
        serverDialogOpen = true
        val density = resources.displayMetrics.density
        val pad = (20 * density).toInt()

        val group = RadioGroup(this).apply { orientation = RadioGroup.HORIZONTAL }
        val rLocal = RadioButton(this).apply { id = View.generateViewId(); text = "🏠 Local" }
        val rTail = RadioButton(this).apply { id = View.generateViewId(); text = "🌐 Tailscale" }
        group.addView(rLocal)
        group.addView(rTail)
        group.check(if (mode() == "tailscale") rTail.id else rLocal.id)

        fun field(value: String, hint: String) = EditText(this).apply {
            setText(value)
            this.hint = hint
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            setSingleLine()
        }
        fun caption(text: String) = TextView(this).apply {
            this.text = text
            setPadding(0, pad / 2, 0, 0)
        }
        val local = field(localUrl().ifEmpty { DEFAULT_LOCAL }, DEFAULT_LOCAL)
        val tail = field(tailscaleUrl(), "http://100.x.y.z:8473")

        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad, pad / 2, pad, 0)
            addView(caption("Mode de connexion"))
            addView(group)
            addView(caption("Adresse locale (wifi de la maison)"))
            addView(local)
            addView(caption("Adresse Tailscale (à l'extérieur), facultatif"))
            addView(tail)
        }

        AlertDialog.Builder(this)
            .setTitle("Connexion au CasaOS")
            .setMessage(message ?: "Si l'adresse du mode choisi ne répond pas, l'appli essaie l'autre.")
            .setView(box)
            .setCancelable(serverUrl().isNotEmpty())
            .setOnDismissListener { serverDialogOpen = false }
            .setPositiveButton("OK") { _, _ ->
                val chosen = if (group.checkedRadioButtonId == rTail.id) "tailscale" else "local"
                prefs.edit()
                    .putString("local", clean(local.text.toString()))
                    .putString("tailscale", clean(tail.text.toString()))
                    .putString("mode", chosen)
                    .apply()
                triedOther = false
                if (serverUrl().isEmpty()) askServer("Indique au moins une adresse.") else open()
            }
            .setNeutralButton("Réessayer") { _, _ -> triedOther = false; open() }
            .show()
    }

    companion object {
        private const val REQUEST_PHOTO = 1
        private const val REQUEST_FILE = 2
        private const val DEFAULT_LOCAL = "http://192.168.1.27:8473"
    }
}
