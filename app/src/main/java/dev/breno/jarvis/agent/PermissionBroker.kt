package dev.breno.jarvis.agent

import android.content.Context
import android.content.pm.PackageManager
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/**
 * Deixa uma ferramenta pedir permissão do Android no meio da conversa ("liga pra mãe" precisa de
 * acesso aos contatos). A Activity observa [requests], mostra o pedido do sistema e devolve o
 * resultado em [onResult].
 */
class PermissionBroker(private val context: Context) {
    private val _requests = MutableStateFlow<List<String>?>(null)
    val requests: StateFlow<List<String>?> = _requests.asStateFlow()
    private var pending: CompletableDeferred<Boolean>? = null
    private val mutex = Mutex()

    fun hasAll(permissions: List<String>) = permissions.all {
        ContextCompat.checkSelfPermission(context, it) == PackageManager.PERMISSION_GRANTED
    }

    /** true se todas as permissões estão (ou foram agora) concedidas. */
    suspend fun request(vararg permissions: String): Boolean = mutex.withLock {
        val list = permissions.toList()
        if (hasAll(list)) return@withLock true
        val deferred = CompletableDeferred<Boolean>()
        pending = deferred
        _requests.value = list
        try {
            deferred.await()
        } finally {
            _requests.value = null
            pending = null
        }
    }

    fun onResult(granted: Map<String, Boolean>) {
        pending?.complete(granted.isNotEmpty() && granted.values.all { it })
    }
}
