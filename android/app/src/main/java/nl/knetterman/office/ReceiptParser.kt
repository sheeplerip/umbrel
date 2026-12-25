package nl.knetterman.office
import java.time.LocalDate
import java.util.Locale
data class ParsedReceipt(val supplier:String?,val date:LocalDate?,val subtotal:Long?,val vat:Long?,val total:Long?,val currency:String,val category:String,val payment:String,val description:String,val reviewFlags:List<String>)
/** Offline parser with ranked total labels, EU/US amounts, VAT and category hints. Amounts are cents. */
object ReceiptParser {
 private val amountPattern=Regex("""(?<!\d)(?:\d{1,3}(?:[. ]\d{3})+(?:,\d{2})?|\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\d+(?:[,.]\d{2}))(?!\d)""")
 private val isoDate=Regex("""\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b""")
 private val localDate=Regex("""\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})\b""")
 private val negative=listOf("subtotaal","sub total","subtotal","btw","vat","tax","belasting","korting","discount","wisselgeld","change","cash tendered","contant ontvangen","besparing")
 fun parse(raw:String):ParsedReceipt {
  val lines=raw.lines().map{it.trim().replace(Regex("""\s+""")," ")}.filter{it.isNotBlank()}
  val supplier=supplier(lines);val date=date(raw);val total=total(lines)
  val subtotal=labeled(lines,listOf("subtotaal","subtotal","sub total","excl btw","excl. btw","netto"))
  val vat=lines.filter{Regex("""\b(btw|vat|tax)\b""",RegexOption.IGNORE_CASE).containsMatchIn(it)&&!it.contains("btw nummer",true)}.mapNotNull{amounts(it).lastOrNull()}.takeIf{it.isNotEmpty()}?.sum()
  val currency=when{raw.contains("€")||raw.contains("EUR",true)->"EUR";raw.contains("£")||raw.contains("GBP",true)->"GBP";raw.contains("$")||raw.contains("USD",true)->"USD";raw.contains("CHF",true)->"CHF";else->"EUR"}
  val payment=when{Regex("""\b(pin|debit|credit|visa|mastercard|maestro|bankpas|kaart)\b""",RegexOption.IGNORE_CASE).containsMatchIn(raw)->"Card";Regex("""\b(contant|cash)\b""",RegexOption.IGNORE_CASE).containsMatchIn(raw)->"Cash";Regex("""\b(ideal|paypal)\b""",RegexOption.IGNORE_CASE).containsMatchIn(raw)->"Online";else->"Unknown"}
  val flags=mutableListOf<String>()
  if(supplier==null)flags+="supplier not recognized"
  if(date==null)flags+="transaction date not recognized"
  if(total==null)flags+="total not recognized"
  if(subtotal!=null&&vat!=null&&total!=null&&kotlin.math.abs(subtotal+vat-total)>2L)flags+="subtotal + VAT does not equal total"
  if(total!=null&&subtotal!=null&&subtotal>total)flags+="subtotal exceeds total"
  return ParsedReceipt(supplier,date,subtotal,vat,total,currency,category(raw+" "+supplier.orEmpty()),payment,description(lines),flags)
 }
 fun parseDate(value:String):LocalDate?=date(value)
 private fun supplier(lines:List<String>):String? {
  val reject=listOf("kassabon","bonnummer","receipt","factuur","invoice","www.","http","telefoon","tel.","kvk","btw nr","datum")
  return lines.take(8).firstOrNull{line->val letters=line.count{it.isLetter()};val digits=line.count{it.isDigit()};letters>=3&&digits<=letters&&!amountPattern.containsMatchIn(line)&&line.length<=55&&reject.none{line.contains(it,true)}}?.trim('*','-','=',' ')
 }
 private fun date(text:String):LocalDate? {
  isoDate.find(text)?.let{m->val(y,mo,d)=m.destructured;safeDate(y.toInt(),mo.toInt(),d.toInt())?.let{return it}}
  localDate.find(text)?.let{m->val(a,b,yr)=m.destructured;val year=yr.toInt().let{if(it<100)2000+it else it};val x=a.toInt();val y=b.toInt();return if(y>12)safeDate(year,x,y) else safeDate(year,y,x)?:safeDate(year,x,y)}
  return null
 }
 private fun safeDate(y:Int,m:Int,d:Int)=runCatching{LocalDate.of(y,m,d)}.getOrNull()
 private fun total(lines:List<String>):Long? {
  val candidates=lines.mapNotNull{line->
   val lower=line.lowercase(Locale.ROOT)
   val strongTotal=listOf("te betalen","amount due","grand total","eindtotaal","totaal incl","total due","balance due").any{lower.contains(it)}
   if(negative.any{lower.contains(it)}&&!strongTotal)return@mapNotNull null
   val rank=when{listOf("te betalen","amount due","grand total","eindtotaal").any{lower.contains(it)}->5;listOf("totaal incl","total due","balance due").any{lower.contains(it)}->4;Regex("""\b(totaal|total)\b""").containsMatchIn(lower)->3;lower.contains("betaald")||lower.contains("amount paid")->2;else->0}
   amounts(line).lastOrNull()?.let{if(rank>0)rank to it else null}
  }
  if(candidates.isNotEmpty())return candidates.maxWithOrNull(compareBy<Pair<Int,Long>>{it.first}.thenBy{it.second})?.second
  return lines.filter{line->negative.none{line.contains(it,true)}}.flatMap{amounts(it)}.maxOrNull()
 }
 private fun labeled(lines:List<String>,labels:List<String>):Long?=lines.filter{line->labels.any{line.contains(it,true)}}.flatMap{amounts(it)}.lastOrNull()
 private fun amounts(line:String)=amountPattern.findAll(line).mapNotNull{toMinor(it.value)}.toList()
 private fun toMinor(token:String):Long? {
  val t=token.replace(" ","");val dot=t.lastIndexOf('.');val comma=t.lastIndexOf(',')
  val normalized=when{dot>=0&&comma>=0&&comma>dot->t.replace(".","").replace(",",".");dot>=0&&comma>=0&&dot>comma->t.replace(",","");comma>=0->t.replace(".","").replace(",",".");else->t}
  return runCatching{(normalized.toBigDecimal()*100.toBigDecimal()).toLong()}.getOrNull()
 }
 private fun description(lines:List<String>)=lines.firstOrNull{it.length in 5..90&&amountPattern.containsMatchIn(it)&&!listOf("totaal","total","subtotaal","subtotal","btw","vat","tax").any{w->it.contains(w,true)}}?.take(80).orEmpty()
 private fun category(text:String):String {
  val t=text.lowercase(Locale.ROOT)
  val rules=linkedMapOf(
   "Fuel & transport" to listOf("shell","esso","tango","totalenergies","tankstation","benzine","diesel","parking","parkeren","ov-chip","ns.nl","taxi"),
   "Tools & equipment" to listOf("gereedschap","tool","bouwmarkt","gamma","karwei","hornbach","praxis","machine","hardware"),
   "Materials" to listOf("materiaal","materialen","hout","schroef","cement","verf","installatie"),
   "Office supplies" to listOf("kantoor","office","papier","printer","inkt","stationery"),
   "Telecommunications" to listOf("kpn","ziggo","vodafone","t-mobile","telefoon","internet"),
   "Software & subscriptions" to listOf("microsoft","adobe","google workspace","hosting","subscription","abonnement","software"),
   "Utilities" to listOf("energiekosten","elektra","electricity","waterbedrijf","vitens","gasverbruik"),
   "Meals & hospitality" to listOf("restaurant","cafe","café","lunch","diner","horeca","bakker","broodjes","coffee"),
   "Travel" to listOf("hotel","booking.com","airbnb","trein","ns international","vliegticket"),
   "Health" to listOf("apotheek","pharmacy","drogist","medisch"),
   "Groceries" to listOf("supermarkt","albert heijn","jumbo","lidl","aldi","plus supermarkt","grocery"))
  return rules.entries.firstOrNull{(_,words)->words.any{t.contains(it)}}?.key?:"Other"
 }
 fun parseMoney(value:String):Long?=toMinor(value.trim().replace(Regex("""[€£$]"""),"").replace(Regex("""\s"""),""))
 fun money(cents:Long):String {val sign=if(cents<0)"-" else "";val n=kotlin.math.abs(cents);return sign+(n/100)+"."+(n%100).toString().padStart(2,'0')}
}