package nl.knetterman.office

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

class MainActivity : ComponentActivity() {
 override fun onCreate(savedInstanceState: Bundle?) { super.onCreate(savedInstanceState)
  val shared: Uri? = if (intent?.action == Intent.ACTION_SEND) intent.getParcelableExtra(Intent.EXTRA_STREAM) else null
  setContent { MaterialTheme { Surface(Modifier.fillMaxSize()) { Column(Modifier.padding(24.dp)) {
   Text("Knetterman's Office", style=MaterialTheme.typography.headlineMedium)
   Spacer(Modifier.height(12.dp))
   Text("Private business administration")
   Spacer(Modifier.height(20.dp))
   Text(if (shared != null) "Document received. Connect to your Office server to archive it." else "Android companion — development foundation")
   Text("Server API and offline sync are being connected in the next implementation slice.")
  } } } }
 }
}
