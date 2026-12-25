package nl.knetterman.office
import org.junit.Assert.*
import org.junit.Test
import java.io.ByteArrayInputStream
import java.util.zip.ZipInputStream
class ReceiptParserTest {
 @Test fun parsesDutchReceiptAndEuroAmounts(){
  val p=ReceiptParser.parse("GAMMA\n12-11-2026\nSubtotaal 100,00\nBTW 21% 21,00\nTOTAAL EUR 121,00\nPIN")
  assertEquals("GAMMA",p.supplier);assertEquals("2026-11-12",p.date.toString());assertEquals(12100L,p.total)
  assertEquals(2100L,p.vat);assertEquals(10000L,p.subtotal);assertEquals("EUR",p.currency);assertEquals("Card",p.payment);assertTrue(p.reviewFlags.isEmpty())
 }
 @Test fun totalWinsOverSubtotal(){
  val p=ReceiptParser.parse("Shop Example\n2026-10-04\nSubtotaal 80,00\nBTW 16,80\nTotaal te betalen 96,80")
  assertEquals(9680L,p.total)
 }
 @Test fun handlesDotDecimalAndUsDate(){
  val p=ReceiptParser.parse("Example Store\n03/14/2026\nTOTAL $1,234.56")
  assertEquals(123456L,p.total);assertEquals("2026-03-14",p.date.toString());assertEquals("USD",p.currency)
 }
 @Test fun flagsMissingFields(){val p=ReceiptParser.parse("Kassa bon\nDank u");assertNull(p.total);assertTrue(p.reviewFlags.isNotEmpty())}
 @Test fun totalInclVatLineStillWins(){
  val p=ReceiptParser.parse("Voorbeeldwinkel\n2026-12-01\nSubtotaal 100,00\nBTW 21,00\nTotaal incl. BTW 121,00")
  assertEquals(12100L,p.total)
 }
 @Test fun xlsxIsAValidWorkbookWithTwoSheets(){
  val bytes=ExpenseWorkbook.xlsx(emptyList())
  val names=mutableSetOf<String>()
  ZipInputStream(ByteArrayInputStream(bytes)).use{zip->while(true){val entry=zip.nextEntry?:break;names.add(entry.name)}}
  assertTrue(names.contains("xl/worksheets/sheet1.xml"))
  assertTrue(names.contains("xl/worksheets/sheet2.xml"))
  assertTrue(names.contains("xl/styles.xml"))
 }

}