package dev.breno.jarvis

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.content.pm.PackageManager
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import android.view.WindowManager
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.launch
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import dev.breno.jarvis.ui.JarvisScreen
import dev.breno.jarvis.ui.SettingsScreen
import dev.breno.jarvis.ui.theme.JarvisTheme

class MainActivity : ComponentActivity() {

    private val viewModel: JarvisViewModel by viewModels()

    private val micPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) viewModel.onOrbTapped() else viewModel.onPermissionDenied()
    }

    /** Permissões pedidas pelas ferramentas no meio da conversa (contatos, agenda, localização…). */
    private val toolPermissions = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { result ->
        viewModel.permissions.onResult(result)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                viewModel.permissions.requests.collect { perms ->
                    if (perms != null) toolPermissions.launch(perms.toTypedArray())
                }
            }
        }
        setContent {
            JarvisTheme {
                val state by viewModel.state.collectAsStateWithLifecycle()
                // Mãos livres: a tela não apaga enquanto o Jarvis espera a palavra "Jarvis".
                val keepOn = state.settings.handsFree
                LaunchedEffect(keepOn) {
                    if (keepOn) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                    else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                }
                if (state.showSettings) {
                    SettingsScreen(
                        initial = state.settings,
                        discovery = state.discovery,
                        onDiscover = viewModel::discoverPc,
                        onPair = viewModel::pairWithCode,
                        onClearConversation = viewModel::clearConversation,
                        onClearMemory = viewModel::clearMemory,
                        memoryCount = viewModel.memory.all().size,
                        onSave = viewModel::saveSettings,
                        onCancel = viewModel::closeSettings,
                    )
                } else {
                    JarvisScreen(
                        state = state,
                        onOrbTap = ::onOrbTap,
                        onConversationModeChange = viewModel::setConversationMode,
                        onPcStatusTap = viewModel::refreshPcTools,
                        onOpenSettings = viewModel::openSettings,
                        onHandsFreeChange = ::onHandsFreeChange,
                        onOpenUpdate = ::openUrl,
                        onDismissUpdate = viewModel::dismissUpdate,
                    )
                }
            }
        }
    }

    override fun onStart() {
        super.onStart()
        viewModel.setForeground(true)
    }

    override fun onStop() {
        viewModel.setForeground(false)
        super.onStop()
    }

    private val handsFreeMic = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) viewModel.setHandsFree(true) else viewModel.onPermissionDenied()
    }

    private fun onHandsFreeChange(enabled: Boolean) {
        val granted = ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) ==
            PackageManager.PERMISSION_GRANTED
        if (enabled && !granted) handsFreeMic.launch(Manifest.permission.RECORD_AUDIO) else viewModel.setHandsFree(enabled)
    }

    private fun openUrl(url: String) {
        runCatching { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) }
    }

    private fun onOrbTap() {
        val granted = ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) ==
            PackageManager.PERMISSION_GRANTED
        if (granted) viewModel.onOrbTapped() else micPermission.launch(Manifest.permission.RECORD_AUDIO)
    }
}
