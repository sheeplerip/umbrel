package nl.knetterman.office

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.pdf.PdfRenderer
import android.net.Uri
import android.os.Bundle
import android.os.ParcelFileDescriptor
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import com.google.android.gms.tasks.Tasks
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.latin.TextRecognizerOptions
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.time.Instant
import java.time.LocalDate
import java.util.UUID

private val Ink=Color(0xFF101820); private val Panel=Color(0xFF1A2731); private val Gold=Color(0xFFD7A84C)

data class Receipt(val id:String,val name:String,val path:String,val created:String,val supplier:String="",val date:String="",val total:String="",val vat:String="",val category:String="Other",val payment:String="Unknown",val notes:String="",val ocr:String="") {
 fun json()=JSONObject().put("id",id).put("name",name).put("path",path).put("created",created).put("supplier",supplier).put("date",date).put("total",total).put("vat",vat).put("category",category).put("payment",payment).put("notes",notes).put("ocr",ocr)
 companion object { fun parse(j:JSONObject)=Receipt(j.optString("id"),j.optString("name"),j.optString("path"),j.optString("created"),j.optString("supplier"),j.optString("date"),j.optString("total"),j.optString("vat"),j.optString("category","Other"),j.optString("payment","Unknown"),j.optString("notes"),j.optString("ocr")) }
}
class ReceiptStore(private val root:File) {
 private val folder=File(root,"receipts").apply{mkdirs()}; private val index=File(root,"receipts.txt")
 @Synchronized fun all():List<Receipt> = if(!index.exists()) emptyList() else index.readLines().mapNotNull{runCatching{Receipt.parse(JSONObject(it))}.getOrNull()}.sortedByDescending{it.created}
 @Synchronized fun save(r:Receipt) { val list=all().filterNot{it.id==r.id}+r; val tmp=File(root,"receipts.txt.tmp"); tmp.writeText(list.sortedBy{it.created}.joinToString("\n"){it.json().toString()}+"\n"); if(index.exists()&&!index.delete()) error("Cannot update receipts.txt"); if(!tmp.renameTo(index)) error("Cannot save receipts.txt") }
 fun newFile(ext:String)=File(folder,"receipt-${UUID.randomUUID()}.$ext")
 fun copy(uri:Uri,resolver:android.content.ContentResolver):File { val mime=resolver.getType(uri)?: "image/jpeg"; val ext=when(mime){"application/pdf"->"pdf";"image/png"->"png";"image/webp"->"webp";else->"jpg"}; val out=newFile(ext); resolver.openInputStream(uri).use{input->requireNotNull(input){"Cannot open selected file"};out.outputStream().use{input.copyTo(it)}};return out }
}
class MainActivity:ComponentActivity(){
 private var cameraFile:File?=null
 override fun onCreate(savedInstanceState:Bundle?){super.onCreate(savedInstanceState);setContent{MaterialTheme(colorScheme=darkColorScheme(primary=Gold,background=Ink,surface=Panel,onSurface=Color.White)){ReceiptApp(this,ReceiptStore(filesDir),if(intent?.action==android.content.Intent.ACTION_SEND) intent?.getParcelableExtra(android.content.Intent.EXTRA_STREAM) else null)}}}
 fun cameraUri():Uri {cameraFile=ReceiptStore(filesDir).newFile("jpg");return FileProvider.getUriForFile(this,"$packageName.fileprovider",cameraFile!!)}
 fun capturedFile()=cameraFile
 fun importUri(uri:Uri)=ReceiptStore(filesDir).copy(uri,contentResolver)
 fun recognize(file:File):String {
  val recognizer=TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS); val output=StringBuilder()
  try {
   if(file.extension.equals("pdf",true)){
    ParcelFileDescriptor.open(file,ParcelFileDescriptor.MODE_READ_ONLY).use{fd->PdfRenderer(fd).use{pdf->for(i in 0 until minOf(pdf.pageCount,10)){pdf.openPage(i).use{page->val scale=minOf(1800f/page.width,2400f/page.height);val bmp=Bitmap.createBitmap((page.width*scale).toInt().coerceAtLeast(1),(page.height*scale).toInt().coerceAtLeast(1),Bitmap.Config.ARGB_8888);page.render(bmp,null,android.graphics.Matrix().apply{postScale(scale,scale)},PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);try{val t=Tasks.await(recognizer.process(InputImage.fromBitmap(bmp,0))).text;if(t.isNotBlank())output.append("\n--- Page ${i+1} ---\n").append(t)}finally{bmp.recycle()}}}}}
   }else{val bounds=BitmapFactory.Options().apply{inJustDecodeBounds=true};BitmapFactory.decodeFile(file.path,bounds);var sample=1;while(bounds.outWidth/sample>2400||bounds.outHeight/sample>3200)sample*=2;val bmp=BitmapFactory.decodeFile(file.path,BitmapFactory.Options().apply{inSampleSize=sample})?:error("Could not read image");try{output.append(Tasks.await(recognizer.process(InputImage.fromBitmap(bmp,0))).text)}finally{bmp.recycle()}}
  }finally{recognizer.close()};return output.toString().trim()
 }
}
@Composable private fun ReceiptApp(activity:MainActivity,store:ReceiptStore,shared:Uri?){
 val scope=rememberCoroutineScope();var list by remember{mutableStateOf(store.all())};var selected by remember{mutableStateOf<Receipt?>(null)};var busy by remember{mutableStateOf(false)};var message by remember{mutableStateOf("")}
 fun scan(file:File){scope.launch{busy=true;message="Recognizing text on this phone…";try{val text=withContext(Dispatchers.IO){activity.recognize(file)};val r=Receipt(UUID.randomUUID().toString(),file.name,file.path,Instant.now().toString(),date=LocalDate.now().toString(),ocr=text);withContext(Dispatchers.IO){store.save(r)};list=store.all();selected=r;message=if(text.isBlank())"No text detected; enter details manually." else "Text extracted. Verify all suggested details."}catch(e:Exception){message=e.message?: "Could not scan receipt"}finally{busy=false}}}
 val camera=rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()){ok->if(ok)activity.capturedFile()?.let{scan(it)}else message="Camera capture cancelled"}
 val picker=rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()){uri->if(uri!=null)scope.launch{busy=true;try{val f=withContext(Dispatchers.IO){activity.importUri(uri)};scan(f)}catch(e:Exception){message=e.message?: "Import failed";busy=false}}}
 LaunchedEffect(shared){if(shared!=null)runCatching{activity.importUri(shared)}.onSuccess{scan(it)}.onFailure{message=it.message?: "Import failed"}}
 Surface(Modifier.fillMaxSize(),color=Ink){Column(Modifier.fillMaxSize().padding(18.dp)){
  Row(verticalAlignment=Alignment.CenterVertically){Column(Modifier.weight(1f)){Text("Knetterman's Office",fontSize=22.sp,fontWeight=FontWeight.Bold);Text("LOCAL RECEIPT SCANNER",color=Gold,fontSize=10.sp,letterSpacing=1.5.sp)};Text("${list.size} saved",color=Color.LightGray)}
  Spacer(Modifier.height(18.dp))
  if(selected==null){
   Text("Income & expenses",style=MaterialTheme.typography.headlineSmall,fontWeight=FontWeight.Bold);Text("Capture a receipt or import a photo/PDF. Text recognition runs offline on this phone. No login or server.",color=Color.LightGray)
   Spacer(Modifier.height(12.dp));Button(onClick={camera.launch(activity.cameraUri())},modifier=Modifier.fillMaxWidth(),enabled=!busy){Text("Take receipt photo")}
   OutlinedButton(onClick={picker.launch(arrayOf("image/*","application/pdf"))},modifier=Modifier.fillMaxWidth(),enabled=!busy){Text("Import image or PDF")}
   if(busy)LinearProgressIndicator(Modifier.fillMaxWidth());if(message.isNotBlank())Text(message,color=Gold,modifier=Modifier.padding(vertical=8.dp))
   Text("Saved receipts",fontWeight=FontWeight.Bold,modifier=Modifier.padding(vertical=8.dp))
   LazyColumn(verticalArrangement=Arrangement.spacedBy(8.dp)){items(list, key = { it.id }){r->Card(Modifier.fillMaxWidth().clickable{selected=r},colors=CardDefaults.cardColors(containerColor=Panel)){Column(Modifier.padding(14.dp)){Text(r.supplier.ifBlank{r.name},fontWeight=FontWeight.SemiBold);Text("${r.date} · ${r.total.ifBlank{"Amount not entered"}}",color=Color.LightGray,fontSize=13.sp);Text(if(r.ocr.isBlank())"Manual entry needed" else "Text extracted · tap to review",color=Gold,fontSize=12.sp)}}}}
   Spacer(Modifier.height(6.dp));Text("Text data: files/receipts.txt · Original files: files/receipts/",fontSize=11.sp,color=Color.Gray)
  }else{ReceiptEditor(selected!!,{selected=null;list=store.all()}){updated->scope.launch{withContext(Dispatchers.IO){store.save(updated)};list=store.all();selected=updated;message="Saved to receipts.txt"}}}
 }}
}
@Composable private fun ReceiptEditor(r:Receipt,onBack:()->Unit,onSave:(Receipt)->Unit){
 var supplier by remember(r.id){mutableStateOf(r.supplier)};var date by remember(r.id){mutableStateOf(r.date)};var total by remember(r.id){mutableStateOf(r.total)};var vat by remember(r.id){mutableStateOf(r.vat)};var category by remember(r.id){mutableStateOf(r.category)};var payment by remember(r.id){mutableStateOf(r.payment)};var notes by remember(r.id){mutableStateOf(r.notes)}
 Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())){TextButton(onClick=onBack){Text("← Receipts")};Text("Review receipt",style=MaterialTheme.typography.headlineSmall,fontWeight=FontWeight.Bold);Text(r.name,color=Color.LightGray,fontSize=12.sp);Spacer(Modifier.height(10.dp))
 OutlinedTextField(supplier,{supplier=it},Modifier.fillMaxWidth(),label={Text("Supplier / shop")},singleLine=true);OutlinedTextField(date,{date=it},Modifier.fillMaxWidth(),label={Text("Date (YYYY-MM-DD)")},singleLine=true);OutlinedTextField(total,{total=it},Modifier.fillMaxWidth(),label={Text("Total amount (€)")},singleLine=true);OutlinedTextField(vat,{vat=it},Modifier.fillMaxWidth(),label={Text("VAT amount (€)")},singleLine=true);OutlinedTextField(category,{category=it},Modifier.fillMaxWidth(),label={Text("Category")},singleLine=true);OutlinedTextField(payment,{payment=it},Modifier.fillMaxWidth(),label={Text("Payment method")},singleLine=true);OutlinedTextField(notes,{notes=it},Modifier.fillMaxWidth(),label={Text("Notes")},minLines=2)
 Spacer(Modifier.height(12.dp));Text("Extracted text",fontWeight=FontWeight.Bold);Surface(color=Panel,shape=MaterialTheme.shapes.medium){Text(r.ocr.ifBlank{"No text detected. Enter details manually."}.take(12000),Modifier.fillMaxWidth().padding(12.dp),fontSize=12.sp)}
 Spacer(Modifier.height(12.dp));Button(onClick={onSave(r.copy(supplier=supplier,date=date,total=total,vat=vat,category=category,payment=payment,notes=notes))},modifier=Modifier.fillMaxWidth()){Text("Save receipt details")};Text("OCR is only a suggestion. Check supplier, date, VAT and total against the original.",color=Color.LightGray,fontSize=12.sp,modifier=Modifier.padding(top=10.dp))
 }
}
