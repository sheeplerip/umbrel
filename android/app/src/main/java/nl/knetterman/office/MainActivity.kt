package nl.knetterman.office
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.ColorMatrix
import android.graphics.ColorMatrixColorFilter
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

private val Ink=Color(0xFF101820)
private val Panel=Color(0xFF1A2731)
private val Gold=Color(0xFFD7A84C)

data class Receipt(
 val id:String,val name:String,val path:String,val created:String,val supplier:String="",val date:String="",
 val total:String="",val vat:String="",val category:String="Other",val payment:String="Unknown",
 val notes:String="",val ocr:String="",val sessionId:String="",val subtotal:String="",
 val currency:String="EUR",val description:String="",val reviewFlags:String=""
) {
 fun json()=JSONObject().put("id",id).put("name",name).put("path",path).put("created",created)
  .put("supplier",supplier).put("date",date).put("total",total).put("vat",vat).put("category",category)
  .put("payment",payment).put("notes",notes).put("ocr",ocr).put("sessionId",sessionId)
  .put("subtotal",subtotal).put("currency",currency).put("description",description).put("reviewFlags",reviewFlags)
 companion object {
  fun parse(j:JSONObject)=Receipt(j.optString("id"),j.optString("name"),j.optString("path"),j.optString("created"),
   j.optString("supplier"),j.optString("date"),j.optString("total"),j.optString("vat"),
   j.optString("category","Other"),j.optString("payment","Unknown"),j.optString("notes"),j.optString("ocr"),
   j.optString("sessionId"),j.optString("subtotal"),j.optString("currency","EUR"),
   j.optString("description"),j.optString("reviewFlags"))
 }
}

class ReceiptStore(private val root:File) {
 private val folder=File(root,"receipts").apply{mkdirs()}
 private val index=File(root,"receipts.txt")
 private val active=File(root,"active-session.txt")
 private val supplierRules=File(root,"supplier-categories.txt")
 @Synchronized fun all():List<Receipt> = if(!index.exists()) emptyList() else index.readLines()
  .mapNotNull{runCatching{Receipt.parse(JSONObject(it))}.getOrNull()}
  .sortedWith(compareBy<Receipt>{it.date.isBlank()}.thenByDescending{it.date}.thenByDescending{it.created})
 @Synchronized fun save(r:Receipt) {
  val rows=all().filterNot{it.id==r.id}+r
  val tmp=File(root,"receipts.txt.tmp")
  tmp.writeText(rows.joinToString("\n"){it.json().toString()}+"\n")
  if(index.exists()&&!index.delete()) error("Cannot update receipts.txt")
  if(!tmp.renameTo(index)) error("Cannot save receipts.txt")
  if(r.supplier.isNotBlank()&&r.category.isNotBlank()) {
   val rules=if(supplierRules.exists()) runCatching{JSONObject(supplierRules.readText())}.getOrDefault(JSONObject()) else JSONObject()
   rules.put(r.supplier.trim().lowercase(),r.category)
   supplierRules.writeText(rules.toString(2))
  }
 }
 @Synchronized fun categoryFor(s:String):String?=if(supplierRules.exists()) runCatching{
  JSONObject(supplierRules.readText()).optString(s.trim().lowercase()).takeIf{it.isNotBlank()}
 }.getOrNull() else null
 @Synchronized fun activeSession():String?=if(active.exists()) active.readText().trim().takeIf{it.isNotBlank()} else null
 @Synchronized fun startSession():String=UUID.randomUUID().toString().also{active.writeText(it)}
 @Synchronized fun finishSession():String?=activeSession().also{if(active.exists())active.delete()}
 fun newFile(ext:String)=File(folder,"receipt-"+UUID.randomUUID()+"."+ext)
 fun copy(uri:Uri,resolver:android.content.ContentResolver):File {
  val mime=resolver.getType(uri)?:"image/jpeg"
  val ext=when(mime){"application/pdf"->"pdf";"image/png"->"png";"image/webp"->"webp";else->"jpg"}
  val out=newFile(ext)
  resolver.openInputStream(uri).use{input->requireNotNull(input){"Cannot open selected file"};out.outputStream().use{input.copyTo(it)}}
  return out
 }
}

class MainActivity:ComponentActivity() {
 private var cameraFile:File?=null
 override fun onCreate(savedInstanceState:Bundle?){super.onCreate(savedInstanceState);setContent{
  MaterialTheme(colorScheme=darkColorScheme(primary=Gold,background=Ink,surface=Panel,onSurface=Color.White)){
   ReceiptApp(this,ReceiptStore(filesDir),if(intent?.action==android.content.Intent.ACTION_SEND) intent?.getParcelableExtra(android.content.Intent.EXTRA_STREAM) else null)
  }
 }}
 fun cameraUri():Uri {cameraFile=ReceiptStore(filesDir).newFile("jpg");return FileProvider.getUriForFile(this,"$packageName.fileprovider",cameraFile!!)}
 fun capturedFile()=cameraFile
 fun importUri(uri:Uri)=ReceiptStore(filesDir).copy(uri,contentResolver)
 private fun recognizeBest(recognizer:com.google.mlkit.vision.text.TextRecognizer,bitmap:Bitmap):String {
  val original=Tasks.await(recognizer.process(InputImage.fromBitmap(bitmap,0))).text
  val enhanced=Bitmap.createBitmap(bitmap.width,bitmap.height,Bitmap.Config.ARGB_8888)
  val matrix=ColorMatrix().apply{setSaturation(0f);setScale(1.35f,1.35f,1.35f,1f)}
  Canvas(enhanced).drawBitmap(bitmap,0f,0f,Paint().apply{colorFilter=ColorMatrixColorFilter(matrix)})
  val improved=try{Tasks.await(recognizer.process(InputImage.fromBitmap(enhanced,0))).text}finally{enhanced.recycle()}
  fun score(text:String):Int {
   val digits=Regex("""\d""").findAll(text).count()
   val labels=listOf("total","totaal","te betalen","btw","vat","eur","amount due")
   return text.length+digits*2+labels.sumOf{if(text.contains(it,true))12 else 0}
  }
  return if(score(improved)>score(original))improved else original
 }
 fun recognize(file:File):String {
  val recognizer=TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS);val out=StringBuilder()
  try {
   if(file.extension.equals("pdf",true)) ParcelFileDescriptor.open(file,ParcelFileDescriptor.MODE_READ_ONLY).use{fd->
    PdfRenderer(fd).use{pdf->for(i in 0 until minOf(pdf.pageCount,10))pdf.openPage(i).use{page->
     val scale=minOf(1800f/page.width,2400f/page.height)
     val bmp=Bitmap.createBitmap((page.width*scale).toInt().coerceAtLeast(1),(page.height*scale).toInt().coerceAtLeast(1),Bitmap.Config.ARGB_8888)
     page.render(bmp,null,android.graphics.Matrix().apply{postScale(scale,scale)},PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
     try{val t=recognizeBest(recognizer,bmp);if(t.isNotBlank())out.append("\n--- Page "+(i+1)+" ---\n").append(t)}finally{bmp.recycle()}
    }}
   } else {
    val bounds=BitmapFactory.Options().apply{inJustDecodeBounds=true};BitmapFactory.decodeFile(file.path,bounds)
    var sample=1;while(bounds.outWidth/sample>2400||bounds.outHeight/sample>3200)sample*=2
    val bmp=BitmapFactory.decodeFile(file.path,BitmapFactory.Options().apply{inSampleSize=sample})?:error("Could not read image")
    try{out.append(Tasks.await(recognizer.process(InputImage.fromBitmap(bmp,0))).text)}finally{bmp.recycle()}
   }
  } finally {recognizer.close()}
  return out.toString().trim()
 }
}

@Composable private fun ReceiptApp(activity:MainActivity,store:ReceiptStore,shared:Uri?) {
 val scope=rememberCoroutineScope()
 var list by remember{mutableStateOf(store.all())}
 var selected by remember{mutableStateOf<Receipt?>(null)}
 var busy by remember{mutableStateOf(false)}
 var message by remember{mutableStateOf("")}
 var activeSession by remember{mutableStateOf(store.activeSession())}
 var completedSession by remember{mutableStateOf<String?>(null)}
 var exportRows by remember{mutableStateOf<List<Receipt>>(emptyList())}
 fun sessionRows(id:String?)=if(id==null)store.all() else store.all().filter{it.sessionId==id}
 fun scan(file:File){scope.launch{
  busy=true;message="Reading receipt on this phone…"
  try{
   val raw=withContext(Dispatchers.IO){activity.recognize(file)}
   val p=ReceiptParser.parse(raw)
   val duplicate=withContext(Dispatchers.IO){
    p.supplier!=null && p.date!=null && p.total!=null && store.all().any{
     it.supplier.equals(p.supplier,ignoreCase=true) && it.date==p.date.toString() && ReceiptParser.parseMoney(it.total)==p.total
    }
   }
   val flags=p.reviewFlags.toMutableList()
   if(duplicate)flags.add("possible duplicate: same supplier, date and total")
   val session=activeSession?:withContext(Dispatchers.IO){store.startSession()}.also{activeSession=it}
   val category=withContext(Dispatchers.IO){store.categoryFor(p.supplier.orEmpty())}?:p.category
   val r=Receipt(UUID.randomUUID().toString(),file.name,file.path,Instant.now().toString(),
    supplier=p.supplier.orEmpty(),date=p.date?.toString().orEmpty(),total=p.total?.let{ReceiptParser.money(it)}.orEmpty(),
    vat=p.vat?.let{ReceiptParser.money(it)}.orEmpty(),category=category,payment=p.payment,ocr=raw,sessionId=session,
    subtotal=p.subtotal?.let{ReceiptParser.money(it)}.orEmpty(),currency=p.currency,description=p.description,
    reviewFlags=flags.joinToString("; "))
   withContext(Dispatchers.IO){store.save(r)};list=store.all();selected=r
   message=if(raw.isBlank())"No text detected; enter details manually." else if(r.reviewFlags.isNotBlank())"Receipt read. Check: "+r.reviewFlags else "Receipt read. Verify the suggested details."
  }catch(e:Exception){message=e.message?:"Could not scan receipt"}finally{busy=false}
 }}
 val camera=rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()){ok->if(ok)activity.capturedFile()?.let{scan(it)}else message="Camera capture cancelled"}
 val picker=rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()){uri->if(uri!=null)scope.launch{
  busy=true;try{val f=withContext(Dispatchers.IO){activity.importUri(uri)};scan(f)}catch(e:Exception){message=e.message?:"Import failed";busy=false}
 }}
 var pendingBytes by remember{mutableStateOf<ByteArray?>(null)}
 val xlsx=rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")){uri->
  val bytes=pendingBytes
  if(uri!=null&&bytes!=null)scope.launch{runCatching{withContext(Dispatchers.IO){activity.contentResolver.openOutputStream(uri)?.use{it.write(bytes)}?:error("Cannot create Excel file")}}
   .onSuccess{message="Excel workbook exported."}.onFailure{message=it.message?:"Export failed"};pendingBytes=null}
 }
 val csv=rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("text/csv")){uri->
  if(uri!=null)scope.launch{runCatching{withContext(Dispatchers.IO){activity.contentResolver.openOutputStream(uri)?.bufferedWriter()?.use{it.write(ExpenseWorkbook.csv(exportRows))}?:error("Cannot create CSV file")}}
   .onSuccess{message="CSV exported."}.onFailure{message=it.message?:"Export failed"}}
 }
 LaunchedEffect(shared){if(shared!=null)runCatching{if(activeSession==null)activeSession=store.startSession();activity.importUri(shared)}
  .onSuccess{scan(it)}.onFailure{message=it.message?:"Import failed"}}
 Surface(Modifier.fillMaxSize(),color=Ink) {
  if(selected!=null) ReceiptEditor(selected!!,{selected=null;list=store.all()}){updated->scope.launch{
   withContext(Dispatchers.IO){store.save(updated)};list=store.all();selected=null;message="Receipt saved. You can scan the next one."
  }} else Column(Modifier.fillMaxSize().padding(18.dp)){
   Row(verticalAlignment=Alignment.CenterVertically){Column(Modifier.weight(1f)){
    Text("Knetterman's Office",fontSize=22.sp,fontWeight=FontWeight.Bold);Text("EXPENSE SCANNER",color=Gold,fontSize=10.sp,letterSpacing=1.5.sp)
   };Text(list.size.toString()+" saved",color=Color.LightGray)}
   Spacer(Modifier.height(16.dp))
   if(activeSession==null){
    Text("Expense sessions",style=MaterialTheme.typography.headlineSmall,fontWeight=FontWeight.Bold)
    Text("Start a session, photograph every receipt, review the extracted details and export one sorted expense workbook.",color=Color.LightGray)
    Spacer(Modifier.height(10.dp))
    Button(onClick={activeSession=store.startSession();completedSession=null;message="Session started. Take your first receipt."},modifier=Modifier.fillMaxWidth()){Text("Start new session")}
   }else{
    val rows=sessionRows(activeSession);val sum=rows.mapNotNull{ReceiptParser.parseMoney(it.total)}.sum()
    Card(colors=CardDefaults.cardColors(containerColor=Panel),modifier=Modifier.fillMaxWidth()){Column(Modifier.padding(14.dp)){
     Text("SESSION IN PROGRESS",color=Gold,fontSize=11.sp,fontWeight=FontWeight.Bold)
     Text(rows.size.toString()+" receipts captured",fontSize=20.sp,fontWeight=FontWeight.Bold)
     Text("Captured total: "+ReceiptParser.money(sum)+" EUR",color=Color.LightGray)
    }}
    Spacer(Modifier.height(8.dp))
    Button(onClick={camera.launch(activity.cameraUri())},modifier=Modifier.fillMaxWidth(),enabled=!busy){Text("Take next receipt photo")}
    OutlinedButton(onClick={picker.launch(arrayOf("image/*","application/pdf"))},modifier=Modifier.fillMaxWidth(),enabled=!busy){Text("Import image or PDF")}
    OutlinedButton(onClick={completedSession=activeSession;activeSession=store.finishSession();exportRows=sessionRows(completedSession);message="Session finished. Export your report below."},modifier=Modifier.fillMaxWidth(),enabled=!busy){Text("Finish session")}
   }
   if(busy)LinearProgressIndicator(Modifier.fillMaxWidth())
   if(message.isNotBlank())Text(message,color=Gold,modifier=Modifier.padding(vertical=8.dp))
   val visible=when{activeSession!=null->sessionRows(activeSession);completedSession!=null->sessionRows(completedSession);else->list}
   if(completedSession!=null){
    Text("Session report",fontWeight=FontWeight.Bold,modifier=Modifier.padding(vertical=5.dp))
    Row(horizontalArrangement=Arrangement.spacedBy(8.dp)){
     Button(onClick={exportRows=sessionRows(completedSession);pendingBytes=ExpenseWorkbook.xlsx(exportRows);xlsx.launch("Knettermans-expenses-"+LocalDate.now()+".xlsx")},modifier=Modifier.weight(1f)){Text("Export Excel")}
     OutlinedButton(onClick={exportRows=sessionRows(completedSession);csv.launch("Knettermans-expenses-"+LocalDate.now()+".csv")},modifier=Modifier.weight(1f)){Text("Export CSV")}
    }
   }
   Text(if(activeSession!=null)"Receipts in this session" else "Saved expenses",fontWeight=FontWeight.Bold,modifier=Modifier.padding(vertical=8.dp))
   LazyColumn(verticalArrangement=Arrangement.spacedBy(8.dp),modifier=Modifier.weight(1f)){
    items(visible,key={it.id}){r->Card(Modifier.fillMaxWidth().clickable{selected=r},colors=CardDefaults.cardColors(containerColor=Panel)){
     Column(Modifier.padding(13.dp)){
      Text(r.supplier.ifBlank{r.name},fontWeight=FontWeight.SemiBold)
      Text(r.date.ifBlank{"Date needs review"}+" · "+r.total.ifBlank{"Amount needs review"}+" "+r.currency,color=Color.LightGray,fontSize=13.sp)
      Text(r.category+" · "+(if(r.reviewFlags.isBlank())"Ready to verify" else "Needs review"),color=Gold,fontSize=12.sp)
     }
    }}
   }
   if(activeSession==null&&completedSession==null&&list.isNotEmpty())OutlinedButton(onClick={
    exportRows=list;pendingBytes=ExpenseWorkbook.xlsx(list);xlsx.launch("Knettermans-expenses-"+LocalDate.now()+".xlsx")
   },modifier=Modifier.fillMaxWidth()){Text("Export all expenses to Excel")}
   Text("Offline on this phone · Original scans and readable JSON records stay local",fontSize=11.sp,color=Color.Gray,modifier=Modifier.padding(top=6.dp))
  }
 }
}

@Composable private fun ReceiptEditor(r:Receipt,onBack:()->Unit,onSave:(Receipt)->Unit){
 var supplier by remember(r.id){mutableStateOf(r.supplier)}
 var date by remember(r.id){mutableStateOf(r.date)}
 var subtotal by remember(r.id){mutableStateOf(r.subtotal)}
 var total by remember(r.id){mutableStateOf(r.total)}
 var vat by remember(r.id){mutableStateOf(r.vat)}
 var currency by remember(r.id){mutableStateOf(r.currency)}
 var category by remember(r.id){mutableStateOf(r.category)}
 var payment by remember(r.id){mutableStateOf(r.payment)}
 var description by remember(r.id){mutableStateOf(r.description)}
 var notes by remember(r.id){mutableStateOf(r.notes)}
 Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(18.dp)){
  TextButton(onClick=onBack){Text("← Back to session")}
  Text("Review expense",style=MaterialTheme.typography.headlineSmall,fontWeight=FontWeight.Bold)
  Text(r.name,color=Color.LightGray,fontSize=12.sp)
  if(r.reviewFlags.isNotBlank())Text("Please check: "+r.reviewFlags,color=Gold,fontSize=12.sp,modifier=Modifier.padding(vertical=8.dp))
  Spacer(Modifier.height(8.dp))
  OutlinedTextField(supplier,{supplier=it},Modifier.fillMaxWidth(),label={Text("Supplier / shop")},singleLine=true)
  OutlinedTextField(date,{date=it},Modifier.fillMaxWidth(),label={Text("Transaction date (YYYY-MM-DD)")},singleLine=true)
  OutlinedTextField(description,{description=it},Modifier.fillMaxWidth(),label={Text("Description")},singleLine=true)
  OutlinedTextField(category,{category=it},Modifier.fillMaxWidth(),label={Text("Expense category")},singleLine=true)
  OutlinedTextField(subtotal,{subtotal=it},Modifier.fillMaxWidth(),label={Text("Subtotal excl. VAT")},singleLine=true)
  OutlinedTextField(vat,{vat=it},Modifier.fillMaxWidth(),label={Text("VAT amount")},singleLine=true)
  OutlinedTextField(total,{total=it},Modifier.fillMaxWidth(),label={Text("Total incl. VAT")},singleLine=true)
  OutlinedTextField(currency,{currency=it},Modifier.fillMaxWidth(),label={Text("Currency (ISO code)")},singleLine=true)
  OutlinedTextField(payment,{payment=it},Modifier.fillMaxWidth(),label={Text("Payment method")},singleLine=true)
  OutlinedTextField(notes,{notes=it},Modifier.fillMaxWidth(),label={Text("Notes")},minLines=2)
  Spacer(Modifier.height(10.dp));Text("Original OCR text",fontWeight=FontWeight.Bold)
  Surface(color=Panel,shape=MaterialTheme.shapes.medium){Text(r.ocr.ifBlank{"No text detected."}.take(16000),Modifier.fillMaxWidth().padding(12.dp),fontSize=12.sp)}
  Spacer(Modifier.height(12.dp))
  Button(onClick={onSave(r.copy(supplier=supplier.trim(),date=date.trim(),subtotal=subtotal.trim(),vat=vat.trim(),total=total.trim(),
   currency=currency.trim().uppercase(),category=category.trim().ifBlank{"Other"},payment=payment.trim(),description=description.trim(),notes=notes.trim(),reviewFlags=""))},
   modifier=Modifier.fillMaxWidth()){Text("Save and continue session")}
  Text("OCR is a suggestion. Verify the original receipt before relying on the figures.",color=Color.LightGray,fontSize=12.sp,modifier=Modifier.padding(top=10.dp))
 }
}
