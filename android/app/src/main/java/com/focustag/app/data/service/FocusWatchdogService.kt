package com.focustag.app.data.service

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import com.focustag.app.FocusTagApp
import com.focustag.app.MainActivity
import com.focustag.app.R
import com.focustag.app.data.repository.EnforcementRepository
import com.focustag.app.personal.PersonalMode

/**
 * Foreground watchdog while a class session is armed.
 * Keeps the process off the OEM idle/kill list on Nothing OS without MDM.
 * While running it also keeps the Pi command channel open, so a checkout or
 * transfer reaches the phone even if the Accessibility service is restarting.
 */
class FocusWatchdogService : Service() {

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            releaseChannel()
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
            return START_NOT_STICKY
        }
        ensureChannel()
        val notification = buildNotification()
        if (Build.VERSION.SDK_INT >= 34) {
            ServiceCompat.startForeground(
                this,
                NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
        val app = application as FocusTagApp
        if (!channelHeld && app.isUserUnlocked()) {
            channelHeld = true
            app.channel.acquire(CHANNEL_HOST)
        }
        return START_STICKY
    }

    private var channelHeld = false

    private fun releaseChannel() {
        if (!channelHeld) return
        channelHeld = false
        (application as FocusTagApp).channel.release(CHANNEL_HOST)
    }

    override fun onDestroy() {
        releaseChannel()
        super.onDestroy()
    }

    private fun ensureChannel() {
        val manager = getSystemService(NotificationManager::class.java) ?: return
        // Re-created every time so an existing channel picks up the current name.
        manager.createNotificationChannel(
            NotificationChannel(
                CHANNEL_ID,
                "Focus session",
                NotificationManager.IMPORTANCE_LOW
            ).apply {
                description = "Keeps FocusTag alive while a focus session is on"
                setShowBadge(false)
            }
        )
    }

    /** Personal session (own tag) vs. organization room session, for the notification text. */
    private fun isPersonalSession(): Boolean {
        val owner = FocusTagAccessibilityService.sessionState.get().ownerUserId
            ?: runCatching { EnforcementRepository(applicationContext, "").getDeviceEnforcementOwnerId() }.getOrNull()
        return owner == PersonalMode.OWNER_ID
    }

    private fun buildNotification(): Notification {
        val launch = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_focustag)
            .setContentTitle(if (isPersonalSession()) "Focus mode on" else "Focus on")
            .setContentText(if (isPersonalSession()) "Tap your FocusTag to unlock your apps" else "Classroom lock is active")
            .setOngoing(true)
            .setSilent(true)
            .setContentIntent(launch)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .build()
    }

    companion object {
        private const val CHANNEL_ID = "focus_watchdog"
        private const val NOTIFICATION_ID = 4101
        private const val ACTION_STOP = "com.focustag.app.WATCHDOG_STOP"
        private const val CHANNEL_HOST = "watchdog"

        fun setArmed(context: Context, armed: Boolean) {
            val app = context.applicationContext
            val intent = Intent(app, FocusWatchdogService::class.java)
            // Pi commands can arrive while FocusTag is in the background, where
            // Android 12+ may refuse a foreground-service start (exempt when
            // battery optimisation is off or the app is Device Owner). Never
            // let that crash enforcement: the Accessibility lock is already armed.
            runCatching {
                if (armed) {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                        app.startForegroundService(intent)
                    } else {
                        app.startService(intent)
                    }
                } else {
                    app.startService(intent.setAction(ACTION_STOP))
                }
            }
        }
    }
}
