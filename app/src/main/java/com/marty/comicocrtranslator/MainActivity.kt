package com.marty.comicocrtranslator

import android.app.Activity
import android.content.Intent
import android.media.projection.MediaProjectionManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import com.marty.comicocrtranslator.databinding.ActivityMainBinding

class MainActivity : AppCompatActivity() {
    private lateinit var binding: ActivityMainBinding
    private val projectionManager by lazy {
        getSystemService(MediaProjectionManager::class.java)
    }

    private val requestOverlayPermission = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) {
        updateStatus()
        maybeStartCaptureFlow()
    }

    private val requestScreenCapture = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK && result.data != null) {
            OverlayService.start(this, result.resultCode, result.data!!)
            binding.tvStatus.text = "狀態：懸浮窗已啟動"
        } else {
            binding.tvStatus.text = "狀態：已取消螢幕錄製權限"
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        binding.btnStart.setOnClickListener {
            if (!Settings.canDrawOverlays(this)) {
                requestOverlayPermission.launch(
                    Intent(
                        Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                        Uri.parse("package:$packageName")
                    )
                )
            } else {
                maybeStartCaptureFlow()
            }
        }

        updateStatus()
    }

    private fun maybeStartCaptureFlow() {
        if (!Settings.canDrawOverlays(this)) {
            binding.tvStatus.text = "狀態：請先允許懸浮窗"
            return
        }
        val intent = projectionManager.createScreenCaptureIntent()
        requestScreenCapture.launch(intent)
    }

    private fun updateStatus() {
        binding.tvStatus.text = if (Settings.canDrawOverlays(this)) {
            "狀態：懸浮窗權限已允許"
        } else {
            "狀態：需要懸浮窗權限"
        }
    }
}
