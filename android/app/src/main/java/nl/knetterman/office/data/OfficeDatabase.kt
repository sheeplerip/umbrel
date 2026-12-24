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
import kotlinx.coroutines.flow.Flow

@Entity(tableName = "receipts", indices = [Index(value = ["remoteId"], unique = true)])
data class ReceiptRecord(
    @PrimaryKey val localId: String,
    val remoteId: String?,
    val fileName: String,
    val localPath: String,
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
}

@Database(entities = [ReceiptRecord::class], version = 1, exportSchema = false)
abstract class OfficeDatabase : RoomDatabase() {
    abstract fun receipts(): ReceiptDao
    companion object {
        @Volatile private var instance: OfficeDatabase? = null
        fun get(context: Context): OfficeDatabase = instance ?: synchronized(this) {
            instance ?: Room.databaseBuilder(context.applicationContext, OfficeDatabase::class.java, "knettermans-office-local.db")
                .build().also { instance = it }
        }
    }
}
