package nl.knetterman.office
import java.io.ByteArrayOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
/** Dependency-free Excel Open XML workbook and CSV serializer. */
object ExpenseWorkbook {
 private fun esc(s:String)=s.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;").replace("\"","&quot;").replace("'","&apos;")
 private fun col(n:Int):String {var x=n;val b=StringBuilder();while(x>0){val r=(x-1)%26;b.insert(0,('A'.code+r).toChar());x=(x-1)/26};return b.toString()}
 private fun cell(ref:String,v:String,numeric:Boolean=false,style:Int=0):String =
  if(numeric&&v.toDoubleOrNull()!=null)"""<c r="$ref" s="$style"><v>$v</v></c>"""
  else """<c r="$ref" s="$style" t="inlineStr"><is><t xml:space="preserve">${esc(v)}</t></is></c>"""
 fun xlsx(receipts:List<Receipt>):ByteArray {
  val rows=receipts.sortedWith(compareBy<Receipt>{it.date.isBlank()}.thenBy{it.date}.thenBy{it.supplier})
  val head=listOf("Date","Supplier","Category","Description","Subtotal excl. VAT","VAT","Total incl. VAT","Currency","Payment","Notes","Review")
  val expenses=mutableListOf<List<String>>();expenses+=head
  rows.forEach{r->expenses+=listOf(r.date,r.supplier,r.category,r.description,r.subtotal,r.vat,r.total,r.currency,r.payment,r.notes,r.reviewFlags)}
  val summary=mutableListOf(listOf("Category","Receipts","Total","Currency"))
  rows.groupBy{it.category.ifBlank{"Other"}}.toSortedMap().forEach{(category,items)->items.groupBy{it.currency}.forEach{(currency,group)->summary+=listOf(category,group.size.toString(),ReceiptParser.money(group.mapNotNull{ReceiptParser.parseMoney(it.total)}.sum()),currency)}}
  val out=ByteArrayOutputStream()
  ZipOutputStream(out).use{z->
   fun add(path:String,xml:String){z.putNextEntry(ZipEntry(path));z.write(xml.toByteArray(Charsets.UTF_8));z.closeEntry()}
   add("[Content_Types].xml","""<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>""")
   add("_rels/.rels","""<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>""")
   add("xl/workbook.xml","""<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Expenses" sheetId="1" r:id="rId1"/><sheet name="Category summary" sheetId="2" r:id="rId2"/></sheets></workbook>""")
   add("xl/_rels/workbook.xml.rels","""<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/></Relationships>""")
   add("xl/worksheets/sheet1.xml",sheet(expenses));add("xl/worksheets/sheet2.xml",sheet(summary))
  }
  return out.toByteArray()
 }
 private fun sheet(rows:List<List<String>>):String {
  val summary=rows.firstOrNull()?.firstOrNull()=="Category"
  val widths=if(summary) listOf(30,14,18,14) else listOf(14,28,24,34,20,16,20,12,16,28,32)
  val cols=widths.mapIndexed{index,width->"""<col min="${index+1}" max="${index+1}" width="$width" customWidth="1"/>"""}.joinToString("")
  val body=rows.mapIndexed{ri,row->
   val cells=row.mapIndexed{ci,v->
    val ref=col(ci+1)+(ri+1)
    val numeric=ri>0&&(if(summary)ci==1||ci==2 else ci in 4..6)
    cell(ref,v,numeric,if(ri==0)1 else if(numeric)2 else 0)
   }.joinToString("")
   """<row r="${ri+1}">$cells</row>"""
  }.joinToString("")
  return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>$cols</cols><sheetData>$body</sheetData><autoFilter ref="A1:${col(rows.first().size)}${rows.size}"/></worksheet>"""
 }
 fun csv(receipts:List<Receipt>):String {
  val head=listOf("Date","Supplier","Category","Description","Subtotal excl. VAT","VAT","Total incl. VAT","Currency","Payment","Notes","Review")
  val out=StringBuilder(head.joinToString(",",transform=::csvCell)).append("\r\n")
  receipts.sortedWith(compareBy<Receipt>{it.date.isBlank()}.thenBy{it.date}.thenBy{it.supplier}).forEach{r->
   out.append(listOf(r.date,r.supplier,r.category,r.description,r.subtotal,r.vat,r.total,r.currency,r.payment,r.notes,r.reviewFlags).joinToString(",",transform=::csvCell)).append("\r\n")
  }
  return out.toString()
 }
 private fun csvCell(v:String)=if(v.any{it==','||it=='"'||it=='\n'||it=='\r'})"\""+v.replace("\"","\"\"")+"\"" else v
}