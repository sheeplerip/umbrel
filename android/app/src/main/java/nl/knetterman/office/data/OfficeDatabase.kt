package nl.knetterman.office.data

import android.content.Context
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Index
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.Upsert
import androidx.room.migration.Migration
import androidx.sqlite.db.SupportSQLiteDatabase
import kotlinx.coroutines.flow.Flow

@Entity(tableName = "receipts", indices = [Index(value = ["remoteId"], unique = true)])
data class ReceiptRecord(
    @PrimaryKey val localId: String,
    val remoteId: String?,
    val fileName: String,
    val localPath: String,
    val uploadPath: String? = null,
    val mimeType: String,
    val createdAt: String,
    val syncState: String,
    val ocrStatus: String = "",
    val ocrText: String = "",
    val supplierCandidate: String = "",
    val dateCandidate: String = "",
    val totalCandidate: String = "",
    val vatCandidate: String = "",
    val expensePayload: String? = null,
    val lastError: String? = null
)

@Entity(tableName = "financial_records", indices = [Index(value = ["remoteId"], unique = true)])
data class FinancialRecord(
    @PrimaryKey val localId: String,
    val remoteId: String,
    val kind: String,
    val title: String,
    val amountCents: Int,
    val recordDate: String,
    val counterparty: String,
    val status: String
)

@Dao
interface ReceiptDao {
    @Upsert suspend fun upsert(receipt: ReceiptRecord)
    @Query("SELECT * FROM receipts ORDER BY createdAt DESC")
    fun observeAll(): Flow<List<ReceiptRecord>>
    @Query("SELECT * FROM receipts WHERE syncState IN ('PENDING_UPLOAD','OCR_PENDING','EXPENSE_PENDING') ORDER BY createdAt ASC")
    suspend fun pending(): List<ReceiptRecord>
    @Query("SELECT * FROM receipts WHERE localId = :id LIMIT 1")
    suspend fun byLocalId(id: String): ReceiptRecord?
    @Query("SELECT * FROM receipts WHERE remoteId = :id LIMIT 1")
    suspend fun byRemoteId(id: String): ReceiptRecord?
    @Query("DELETE FROM receipts WHERE localId = :id")
    suspend fun deleteByLocalId(id: String)
    @Query("UPDATE receipts SET remoteId = :remoteId, syncState = 'OCR_PENDING', lastError = NULL WHERE localId = :localId")
    suspend fun markUploaded(localId: String, remoteId: String)
    @Query("UPDATE receipts SET ocrStatus = :status, ocrText = :text, supplierCandidate = :supplier, dateCandidate = :date, totalCandidate = :total, vatCandidate = :vat, syncState = CASE WHEN expensePayload IS NULL THEN 'OCR_READY' ELSE 'EXPENSE_PENDING' END, lastError = NULL WHERE localId = :localId")
    suspend fun saveOcr(localId: String, status: String, text: String, supplier: String, date: String, total: String, vat: String)
}

@Dao
interface FinancialDao {
    @Upsert suspend fun upsert(record: FinancialRecord)
    @Query("SELECT * FROM financial_records ORDER BY recordDate DESC")
    fun observeAll(): Flow<List<FinancialRecord>>
}

@Database(entities = [ReceiptRecord::class, FinancialRecord::class], version = 3, exportSchema = false)
abstract class OfficeDatabase : RoomDatabase() {
    abstract fun receipts(): ReceiptDao
    abstract fun financials(): FinancialDao

    companion object {
        @Volatile private var instance: OfficeDatabase? = null
        private val MIGRATION_1_2 = object : Migration(1, 2) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("CREATE TABLE IF NOT EXISTS financial_records (localId TEXT NOT NULL, remoteId TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, amountCents INTEGER NOT NULL, recordDate TEXT NOT NULL, counterparty TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY(localId))")
                db.execSQL("CREATE UNIQUE INDEX IF NOT EXISTS index_financial_records_remoteId ON financial_records(remoteId)")
            }
        }

        private val MIGRATION_2_3 = object : Migration(2, 3) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE receipts ADD COLUMN uploadPath TEXT")
            }
        }

        fun get(context: Context): OfficeDatabase = instance ?: synchronized(this) {
            instance ?: Room.databaseBuilder(context.applicationContext, OfficeDatabase::class.java, "knettermans-office-local.db")
                .addMigrations(MIGRATION_1_2, MIGRATION_2_3)
                .build().also { instance = it }
        }
    }
}
