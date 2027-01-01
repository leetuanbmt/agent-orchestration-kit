package dev.aok.companion

import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.res.Configuration
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputFilter
import android.text.InputType
import android.text.TextUtils
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.view.accessibility.AccessibilityNodeInfo
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.text.DateFormat
import java.util.Date
import java.util.concurrent.Executors

/**
 * Attention-first, native Android observer. Views are rendered from validated
 * JSON, not a browser or the desktop dashboard. This Activity owns one
 * in-memory pairing and never restores task data after a process restart.
 */
class MainActivity : Activity() {
    private enum class Phase { HOST, PROBING, CODE, PAIRING, OBSERVER }
    private enum class Tab { ATTENTION, PROJECTS, CONNECTION }

    private val handler = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor()
    private var phase = Phase.HOST
    private var tab = Tab.ATTENTION
    private var client: CompanionClient? = null
    private var overview: Overview? = null
    private var detail: TaskDetail? = null
    private var detailStale = false
    private var detailRefreshed: Long? = null
    private var detailIssue: String? = null
    private var selected: TaskKey? = null
    private var project: String? = null
    private var workflow: String? = null
    private var membership: WorkflowDetail? = null
    private var membershipStale = false
    private var membershipIssue: String? = null
    private var originText = ""
    private var issue: String? = null
    private var stale = false
    private var lastRefresh: Long? = null
    private var busy = false
    private var generation = 0L
    private var foreground = false
    private var listLimit = 40
    private var listScroll: ScrollView? = null
    private var detailScroll: ScrollView? = null
    private var hostField: EditText? = null
    private var codeField: EditText? = null
    private var dark = false

    private val background get() = color("#F3F5F7", "#151C24")
    private val surface get() = color("#FFFFFF", "#202A35")
    private val ink get() = color("#182535", "#E8EEF4")
    private val muted get() = color("#526474", "#A8B7C7")
    private val accent get() = color("#1A526F", "#8FD2F4")
    private val softAccent get() = color("#DCEBF2", "#294554")
    private val urgent get() = color("#A72924", "#FFADA6")
    private val blue get() = color("#286485", "#91CBEE")
    private val line get() = color("#DFE5EA", "#384655")

    private val refreshTick = object : Runnable {
        override fun run() {
            if (!foreground || phase != Phase.OBSERVER) return
            refresh()
            handler.postDelayed(this, 12_000)
        }
    }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        // The app never saves a host, cookie, pairing code, task or evidence.
        render(true)
    }

    override fun onStart() {
        super.onStart()
        foreground = true
        render(false)
        if (phase == Phase.OBSERVER) {
            refresh()
            startPolling()
        }
    }

    override fun onStop() {
        foreground = false
        if (phase == Phase.HOST) hostField?.let { originText = it.text.toString() }
        codeField?.text?.clear()
        handler.removeCallbacks(refreshTick)
        generation++
        busy = false
        client?.cancelCurrent()
        if (phase == Phase.PAIRING || phase == Phase.PROBING) {
            // An interrupted redemption may have consumed the code. Do not resend.
            val interrupted = phase == Phase.PAIRING
            client?.disconnect()
            client = null
            phase = Phase.HOST
            issue = if (interrupted) "Pairing interrupted. Restart Companion on the host before pairing again." else null
        } else if (phase == Phase.OBSERVER) {
            stale = true
            if (detail != null) detailStale = true
            if (membership != null) membershipStale = true
        }
        super.onStop()
    }

    override fun onDestroy() {
        generation++
        handler.removeCallbacksAndMessages(null)
        client?.disconnect()
        client = null
        overview = null
        detail = null
        worker.shutdownNow()
        super.onDestroy()
    }

    override fun onConfigurationChanged(configuration: Configuration) {
        // A wider window exposes a contextual split, keeping the exact task key.
        hostField?.let { if (phase == Phase.HOST) originText = it.text.toString() }
        super.onConfigurationChanged(configuration)
        render(false)
    }

    @Deprecated("Legacy native back callback used by this framework-only Activity")
    override fun onBackPressed() {
        when {
            phase == Phase.OBSERVER && selected != null -> closeDetail()
            phase == Phase.OBSERVER && workflow != null -> { clearWorkflow(); listLimit = 40; render(true) }
            phase == Phase.OBSERVER && project != null -> { project = null; listLimit = 40; render(true) }
            phase == Phase.OBSERVER && tab != Tab.ATTENTION -> changeTab(Tab.ATTENTION)
            phase == Phase.OBSERVER -> super.onBackPressed()
            phase == Phase.CODE || phase == Phase.PAIRING || phase == Phase.PROBING -> disconnect(null)
            else -> super.onBackPressed()
        }
    }

    private fun <T> request(operation: () -> T, success: (T) -> Unit, failure: (Failure) -> Unit) {
        if (busy || !foreground) return
        val ticket = generation
        busy = true
        worker.execute {
            val result = runCatching(operation)
            handler.post {
                if (ticket != generation || !foreground || isFinishing || isDestroyed) return@post
                busy = false
                result.fold(success) { error ->
                    failure((error as? CompanionFailure)?.kind ?: Failure.PROTOCOL)
                }
            }
        }
    }

    private fun probe(origin: Origin) {
        if (busy) return
        originText = origin.url
        client?.disconnect()
        val connection = CompanionClient(origin)
        client = connection
        issue = null
        phase = Phase.PROBING
        render(true)
        request({ connection.probe() }, {
            phase = Phase.CODE
            issue = null
            render(true)
        }, { failure ->
            disconnect(message(failure))
        })
    }

    private fun pair(code: String) {
        val connection = client ?: return
        if (busy) return
        phase = Phase.PAIRING
        issue = null
        render(true)
        request({ connection.pair(code) }, {
            phase = Phase.OBSERVER
            issue = null
            stale = false
            lastRefresh = null
            tab = Tab.ATTENTION
            render(true)
            refresh()
            startPolling()
        }, { failure ->
            if (failure == Failure.REJECTED) {
                phase = Phase.CODE
                issue = message(failure)
                render(true)
            } else {
                disconnect(message(failure))
            }
        })
    }

    private fun startPolling() {
        handler.removeCallbacks(refreshTick)
        handler.postDelayed(refreshTick, 12_000)
    }

    private fun refresh(manual: Boolean = false) {
        val connection = client ?: return
        if (phase != Phase.OBSERVER || busy || !foreground) return
        if (detail != null) detailStale = true
        if (membership != null) membershipStale = true
        if (manual || detailStale || membershipStale) render(false, statusOverride = "Refreshing workspace…")
        request({ connection.overview() }, { next ->
            overview = next
            lastRefresh = System.currentTimeMillis()
            issue = null
            stale = false
            if (project !in next.byPid) { project = null; clearWorkflow() }
            val activeWorkflow = currentWorkflow()
            if (activeWorkflow != null && activeWorkflow !in next.workflowKeys) clearWorkflow()
            if (selected != null && selected !in next.allowedKeys &&
                (membership == null || currentWorkflow() == null || selected !in membership!!.allowedKeys)) {
                clearDetail()
                issue = "Task is no longer present in the selected projects."
            }
            // Overview can be fresh while retained detail or membership is
            // stale. Revalidate workflow membership first for its extra keys.
            render(false)
            val key = currentWorkflow()
            if (key != null) loadWorkflow(key)
            else selected?.let { loadDetail(it) }
        }, ::observerError)
    }

    private fun loadDetail(key: TaskKey) {
        val connection = client ?: return
        val scope = overview ?: return
        val allowedMembership = membership?.takeIf { !membershipStale && it.key == currentWorkflow() }
        if ((key !in scope.allowedKeys && key !in allowedMembership?.allowedKeys.orEmpty()) || busy || !foreground) return
        if (detail?.key == key) detailStale = true
        detailIssue = null
        request({ connection.detail(key, scope, allowedMembership) }, { result ->
            if (selected == key) {
                detail = result
                detailStale = false
                detailRefreshed = System.currentTimeMillis()
                detailIssue = null
                render(false)
            } else {
                loadPendingSelection()
            }
        }, { failure ->
            when {
                failure in setOf(Failure.EXPIRED, Failure.TLS, Failure.PROTOCOL) -> observerError(failure)
                selected != key -> loadPendingSelection()
                failure == Failure.NOT_FOUND -> {
                    clearDetail()
                    issue = message(failure)
                    render(true)
                }
                else -> {
                    detailStale = true
                    detailIssue = message(failure)
                    render(false)
                }
            }
        })
    }

    private fun currentWorkflow(): WorkflowKey? {
        val pid = project ?: return null
        val id = workflow ?: return null
        return WorkflowKey(pid, id)
    }

    private fun clearWorkflow() {
        workflow = null
        membership = null
        membershipStale = false
        membershipIssue = null
    }

    private fun loadPendingSelection() {
        val key = currentWorkflow()
        if (key != null && (membership == null || membershipStale)) loadWorkflow(key)
        else selected?.let { loadDetail(it) }
    }

    private fun loadWorkflow(key: WorkflowKey) {
        val connection = client ?: return
        val scope = overview ?: return
        if (key !in scope.workflowKeys || busy || !foreground) return
        membershipIssue = null
        request({ connection.workflow(key, scope) }, { result ->
            if (currentWorkflow() != key) {
                loadPendingSelection()
            } else {
                membership = result
                membershipStale = false
                if (selected != null && selected !in scope.allowedKeys && selected !in result.allowedKeys) {
                    clearDetail()
                    issue = "Selected workflow step is no longer available."
                }
                render(false)
                selected?.let { loadDetail(it) }
            }
        }, { failure ->
            when {
                failure in setOf(Failure.EXPIRED, Failure.TLS, Failure.PROTOCOL) -> observerError(failure)
                currentWorkflow() != key -> loadPendingSelection()
                failure == Failure.NOT_FOUND -> {
                    clearWorkflow()
                    clearDetail()
                    issue = "Workflow is no longer available. Refresh the selected project."
                    render(true)
                }
                else -> {
                    membershipStale = true
                    membershipIssue = message(failure)
                    render(false)
                }
            }
        })
    }

    private fun observerError(failure: Failure) {
        when (failure) {
            Failure.NETWORK, Failure.CANCELLED -> {
                stale = true
                if (detail != null) detailStale = true
                if (membership != null) membershipStale = true
                issue = message(failure)
                render(false)
            }
            else -> disconnect(message(failure))
        }
    }

    private fun disconnect(reason: String?) {
        generation++
        busy = false
        handler.removeCallbacks(refreshTick)
        client?.disconnect()
        client = null
        overview = null
        clearDetail()
        project = null
        clearWorkflow()
        lastRefresh = null
        stale = false
        phase = Phase.HOST
        issue = reason
        render(true)
    }

    private fun message(failure: Failure) = when (failure) {
        Failure.TLS -> "Certificate verification failed. Check the HTTPS host and its trusted certificate."
        Failure.REJECTED -> "Pairing code rejected, used or expired. Check it, or restart Companion on the host."
        Failure.UNCERTAIN_PAIRING -> "Pairing response lost. The code may have been consumed. Restart Companion on the host; no code was resent."
        Failure.EXPIRED -> "Connection expired or was revoked. Restart Companion on the host and pair again."
        Failure.NOT_FOUND -> "Task no longer available in selected scope. Refresh to review current records."
        Failure.NETWORK -> "Host unavailable. Check the network and Companion server."
        Failure.PROTOCOL -> "Host response does not match AOK's read-only Companion contract. Reconnect to a trusted host."
        Failure.CANCELLED -> "Refresh interrupted. Try again when connected."
    }

    private fun color(light: String, night: String) = Color.parseColor(if (dark) night else light)
    private fun dp(value: Int) = (resources.displayMetrics.density * value + 0.5f).toInt()
    private fun column(padding: Int = 0) = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        if (padding > 0) setPadding(dp(padding), dp(padding), dp(padding), dp(padding))
    }
    private fun row() = LinearLayout(this).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
    }
    private fun label(value: String, size: Float = 15f, weight: Boolean = false, tint: Int = ink) =
        TextView(this).apply {
            text = value
            textSize = size
            setTextColor(tint)
            if (weight) typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
            setLineSpacing(dp(2).toFloat(), 1f)
        }
    private fun space(parent: LinearLayout, height: Int) {
        parent.addView(View(this), LinearLayout.LayoutParams(-1, dp(height)))
    }
    private fun separator(parent: LinearLayout) {
        parent.addView(View(this).apply { setBackgroundColor(line) }, LinearLayout.LayoutParams(-1, dp(1)))
    }
    private fun add(parent: LinearLayout, text: String, size: Float = 15f, tint: Int = ink, bold: Boolean = false): TextView =
        label(text, size, bold, tint).also { parent.addView(it, LinearLayout.LayoutParams(-1, -2)) }
    private fun section(parent: LinearLayout, title: String, subtitle: String? = null) {
        space(parent, 22)
        add(parent, title, 18f, ink, true)
        subtitle?.let { add(parent, it, 13f, muted) }
        space(parent, 7)
    }
    private fun button(title: String, action: () -> Unit): Button = Button(this).apply {
        text = title
        isAllCaps = false
        minHeight = dp(48)
        minimumHeight = dp(48)
        textSize = 14f
        setTextColor(accent)
        setOnClickListener { action() }
    }

    private fun actionRow(title: String, subtitle: String, mark: String? = null, tone: Int = muted,
        click: () -> Unit): View {
        return column().apply {
            setPadding(dp(12), dp(13), dp(12), dp(13))
            minimumHeight = dp(64)
            isClickable = true
            isFocusable = true
            val ripple = TypedValue()
            theme.resolveAttribute(android.R.attr.selectableItemBackground, ripple, true)
            setBackgroundResource(ripple.resourceId)
            if (mark != null) add(this, mark, 12f, tone, true).importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            val name = add(this, title, 16f, ink, true)
            name.maxLines = 3
            name.ellipsize = TextUtils.TruncateAt.END
            name.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            val meta = add(this, subtitle, 13f, muted)
            meta.maxLines = 4
            meta.ellipsize = TextUtils.TruncateAt.END
            meta.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            contentDescription = listOfNotNull(mark, title, subtitle).joinToString(". ")
            accessibilityDelegate = object : View.AccessibilityDelegate() {
                override fun onInitializeAccessibilityNodeInfo(host: View, info: AccessibilityNodeInfo) {
                    super.onInitializeAccessibilityNodeInfo(host, info)
                    info.className = "android.widget.Button"
                }
            }
            setOnClickListener { click() }
        }
    }

    private fun input(hint: String, description: String, password: Boolean = false): EditText = EditText(this).apply {
        this.hint = hint
        contentDescription = description
        textSize = 16f
        setTextColor(ink)
        setHintTextColor(muted)
        setSingleLine(true)
        inputType = InputType.TYPE_CLASS_TEXT or if (password)
            InputType.TYPE_TEXT_VARIATION_PASSWORD else InputType.TYPE_TEXT_VARIATION_URI
        filters = arrayOf(InputFilter.LengthFilter(if (password) 128 else 512))
        minimumHeight = dp(52)
        isSaveEnabled = false
        importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO
    }

    private fun hideKeyboard(view: View) {
        (getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager)
            .hideSoftInputFromWindow(view.windowToken, 0)
        view.clearFocus()
    }

    private fun base(): LinearLayout = column().apply {
        setBackgroundColor(this@MainActivity.background)
        if (Build.VERSION.SDK_INT >= 30) {
            setOnApplyWindowInsetsListener { view, insets ->
                val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
                view.setPadding(bars.left, bars.top, bars.right,
                    maxOf(bars.bottom, insets.getInsets(WindowInsets.Type.ime()).bottom))
                WindowInsets.CONSUMED
            }
        } else fitsSystemWindows = true
    }

    private fun render(resetScroll: Boolean, statusOverride: String? = null) {
        dark = (resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES
        val previousList = if (resetScroll) 0 else listScroll?.scrollY ?: 0
        val previousDetail = if (resetScroll) 0 else detailScroll?.scrollY ?: 0
        listScroll = null
        detailScroll = null
        hostField = null
        codeField = null
        // Install the decor before asking PhoneWindow for its insets controller.
        val root = base()
        setContentView(root)
        if (Build.VERSION.SDK_INT >= 30) {
            val icons = android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or
                android.view.WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
            window.insetsController?.setSystemBarsAppearance(if (dark) 0 else icons, icons)
        } else {
            window.decorView.systemUiVisibility = if (dark) 0 else
                View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
        }
        if (phase != Phase.OBSERVER) {
            renderPairing(root)
        } else {
            renderObserver(root, statusOverride)
        }
        listScroll?.let { it.post { it.scrollTo(0, previousList) } }
        detailScroll?.let { it.post { it.scrollTo(0, previousDetail) } }
    }

    private fun renderPairing(root: LinearLayout) {
        val scroll = ScrollView(this)
        root.addView(scroll, LinearLayout.LayoutParams(-1, 0, 1f))
        val wrap = column(24)
        scroll.addView(wrap, ViewGroup.LayoutParams(-1, -2))
        space(wrap, 24)
        add(wrap, "AOK Companion", 27f, ink, true)
        add(wrap, "Engineering workspace · View only", 15f, muted)
        space(wrap, 34)
        if (phase == Phase.HOST || phase == Phase.PROBING) {
            add(wrap, "Connect to an AOK host", 21f, ink, true)
            space(wrap, 8)
            add(wrap, "Use the HTTPS origin printed by Companion on your execution host. The certificate is verified before you enter a code.", 15f, muted)
            space(wrap, 16)
            val host = input("https://host.example:8766", "Host HTTPS origin").apply { id = R.id.host_origin }
            host.setText(originText)
            host.isEnabled = phase == Phase.HOST
            hostField = host
            wrap.addView(host, LinearLayout.LayoutParams(-1, -2))
            val error = add(wrap, issue.orEmpty(), 14f, urgent)
            error.accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            wrap.addView(button(if (phase == Phase.PROBING) "Checking host…" else "Connect") {
                try {
                    val origin = Origin.parse(host.text.toString())
                    hideKeyboard(host)
                    probe(origin)
                } catch (failure: IllegalArgumentException) {
                    error.text = failure.message
                }
            }.apply { isEnabled = phase == Phase.HOST })
            space(wrap, 12)
            add(wrap, "Connect only to a host you control. No public relay or certificate bypass.", 14f, muted)
        } else {
            add(wrap, "Connect to your workspace", 21f, ink, true)
            space(wrap, 8)
            add(wrap, originText, 14f, muted)
            add(wrap, "Enter the one-time pairing code exactly as shown on the host. Codes expire after ten minutes.", 15f, muted)
            space(wrap, 16)
            val code = input("One-time code", "Pairing code", true).apply { id = R.id.pairing_code }
            codeField = code
            code.isEnabled = phase == Phase.CODE
            wrap.addView(code, LinearLayout.LayoutParams(-1, -2))
            val error = add(wrap, issue.orEmpty(), 14f, urgent)
            error.accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            wrap.addView(button(if (phase == Phase.PAIRING) "Pairing…" else "Pair") {
                val value = code.text.toString()
                if (value.isBlank()) {
                    error.text = "Enter the code printed on the host."
                } else {
                    code.text.clear()
                    hideKeyboard(code)
                    pair(value)
                }
            }.apply { isEnabled = phase == Phase.CODE })
            wrap.addView(button("Change host") { disconnect(null) })
        }
    }

    private val wide: Boolean get() = resources.configuration.screenWidthDp >= 720
    private fun renderObserver(root: LinearLayout, statusOverride: String?) {
        val compactDetail = selected != null && !wide
        val heading = when {
            compactDetail -> "Task details"
            tab == Tab.ATTENTION -> "Attention"
            tab == Tab.PROJECTS -> "Projects"
            else -> "Connection"
        }
        val bar = row().apply { setPadding(dp(16), dp(6), dp(12), dp(4)) }
        if (compactDetail) {
            bar.addView(button("‹ Back") { closeDetail() })
        }
        bar.addView(label(heading, 24f, true), LinearLayout.LayoutParams(0, -2, 1f))
        bar.addView(button("Refresh") { refresh(true) }.apply { isEnabled = !busy })
        root.addView(bar, LinearLayout.LayoutParams(-1, -2))
        val status = column()
        status.setPadding(dp(16), 0, dp(16), dp(8))
        val message = statusOverride ?: when {
            stale -> "Stale · Last refresh ${lastRefresh?.let(::formatLocalTime) ?: "not available"}"
            lastRefresh != null -> "Companion · selected projects · view only"
            else -> "Loading workspace…"
        }
        val indicator = add(status, message, 13f, if (stale) urgent else muted, true)
        indicator.accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        issue?.let { add(status, it, 13f, urgent) }
        root.addView(status)
        separator(root)

        val body = row()
        root.addView(body, LinearLayout.LayoutParams(-1, 0, 1f))
        if (compactDetail) {
            body.addView(makeDetail(), LinearLayout.LayoutParams(-1, -1))
        } else {
            val split = wide && tab != Tab.CONNECTION
            body.addView(makeList(), if (split) LinearLayout.LayoutParams(0, -1, 0.46f)
                else LinearLayout.LayoutParams(-1, -1))
            if (split) {
                body.addView(View(this).apply { setBackgroundColor(line) }, LinearLayout.LayoutParams(dp(1), -1))
                body.addView(makeDetail(), LinearLayout.LayoutParams(0, -1, 0.54f))
            }
            val nav = row().apply { setBackgroundColor(surface) }
            for (destination in Tab.values()) {
                val selectedTab = destination == tab
                val title = when (destination) {
                    Tab.ATTENTION -> "Attention"
                    Tab.PROJECTS -> "Projects"
                    Tab.CONNECTION -> "Connection"
                }
                val item = button(title) { changeTab(destination) }.apply {
                    isSelected = selectedTab
                    setTextColor(if (selectedTab) accent else muted)
                    typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
                    setBackground(GradientDrawable().apply {
                        setColor(if (selectedTab) softAccent else Color.TRANSPARENT)
                        cornerRadius = dp(9).toFloat()
                    })
                    minHeight = dp(56)
                }
                nav.addView(item, LinearLayout.LayoutParams(0, -2, 1f).apply {
                    setMargins(dp(4), dp(7), dp(4), dp(7))
                })
            }
            separator(root)
            root.addView(nav, LinearLayout.LayoutParams(-1, -2))
        }
    }

    private fun changeTab(destination: Tab) {
        tab = destination
        clearDetail()
        project = null
        clearWorkflow()
        listLimit = 40
        render(true)
    }

    private fun makeList(): ScrollView = ScrollView(this).apply {
        val content = column(16)
        addView(content, ViewGroup.LayoutParams(-1, -2))
        listScroll = this
        if (tab == Tab.CONNECTION) renderConnection(content)
        else {
            val data = overview
            if (data == null) {
                add(content, if (stale) "No workspace data received." else "Reading selected projects…", 16f, muted)
            } else if (tab == Tab.ATTENTION) renderAttention(content, data)
            else renderProjects(content, data)
        }
    }

    private fun projectLabel(data: Overview, key: TaskKey): String =
        data.byPid[key.pid]?.label ?: key.pid

    private fun attentionName(kind: String?, reason: String? = null): String = when (kind) {
        "runner_dead" -> "Runner interrupted"
        "blocked" -> "Blocked"
        "failed" -> "Failed"
        "review_wait" -> "Awaiting review"
        "needs" -> "Human approval pending"
        "rework_wait" -> "Rework pending"
        "paused" -> if (reason == null) "Paused" else "Paused · $reason"
        null -> "Recorded"
        else -> kind.replace('_', ' ').replaceFirstChar { it.uppercase() }
    }

    private fun stateName(state: String, needsHuman: Boolean = false): String = when (state) {
        "APPROVED" -> if (needsHuman) "Approval pending" else "Approved (recorded)"
        "DONE" -> "Done (recorded)"
        "RUNNING" -> "Running (recorded)"
        "VERIFYING" -> "Verifying (recorded)"
        "REVIEW" -> "Review pending"
        "READY" -> "Ready on host"
        else -> state.lowercase().replace('_', ' ').replaceFirstChar { it.uppercase() }
    }

    private fun age(value: Double?): String {
        if (value == null) return "Time unavailable"
        val minutes = ((System.currentTimeMillis() / 1000.0 - value) / 60).toLong().coerceAtLeast(0)
        return when {
            minutes < 1 -> "just now"
            minutes < 60 -> "${minutes}m ago"
            minutes < 1440 -> "${minutes / 60}h ago"
            else -> "${minutes / 1440}d ago"
        }
    }

    private fun formatLocalTime(value: Long) = DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT).format(Date(value))
    private fun sampleTime(value: Double?) = value?.let { formatLocalTime((it * 1000).toLong()) } ?: "Unavailable"

    private fun renderAttention(content: LinearLayout, data: Overview) {
        add(content, "${data.attention.size} need attention", 23f, ink, true)
        add(content, "${data.projects.size} selected projects · Server priority order", 14f, muted)
        if (data.attention.isEmpty()) {
            space(content, 13)
            add(content, "No exceptions are currently reported.", 15f, muted)
        } else {
            space(content, 12)
            for (entry in data.attention.take(listLimit)) {
                val name = attentionName(entry.kind, entry.reason)
                content.addView(actionRow(entry.objective,
                    "${projectLabel(data, entry.key)} · ${entry.key.tid} · ${age(entry.since)}",
                    name, if (entry.kind in setOf("blocked", "failed", "runner_dead")) urgent else accent) { showTask(entry.key) })
                separator(content)
            }
            more(content, data.attention.size)
        }
        section(content, "Observed active work", "${data.running.size} observed active runners")
        if (data.running.isEmpty()) add(content, "No active runners reported.", 14f, muted)
        for (entry in data.running.take(listLimit)) {
            val task = data.byKey[entry.key]
            content.addView(actionRow(task?.objective ?: entry.key.tid,
                "${projectLabel(data, entry.key)} · ${entry.key.tid} · ${age(entry.started)}",
                if (entry.stage == "check") "Verifying" else "Active on host", blue) { showTask(entry.key) })
            separator(content)
        }
        more(content, data.running.size)
        val ready = data.tasks.filter { it.state == "READY" && !it.orphaned && data.attention.none { a -> a.key == it.key } }
        section(content, "Ready on host", "Open a task to inspect its scope and evidence.")
        if (ready.isEmpty()) add(content, "No ready tasks reported.", 14f, muted)
        for (task in ready.take(listLimit)) {
            content.addView(taskRow(data, task))
            separator(content)
        }
        more(content, ready.size)
    }

    private fun more(content: LinearLayout, total: Int) {
        if (total > listLimit) content.addView(button("Show more (${total - listLimit})") {
            listLimit += 40
            render(false)
        })
    }

    private fun taskRow(data: Overview, task: Task): View = actionRow(task.objective,
        "${projectLabel(data, task.key)} · ${task.key.tid} · ${age(task.updated)}",
        if (task.orphaned) "Checkout missing" else if (task.exception != null) attentionName(task.exception, task.reason) else stateName(task.state, task.needsHuman),
        if (task.orphaned || task.exception in setOf("blocked", "failed", "runner_dead")) urgent else muted) {
        showTask(task.key)
    }

    private fun renderProjects(content: LinearLayout, data: Overview) {
        val current = project?.let { data.byPid[it] }
        if (current == null) {
            add(content, "Selected workspaces", 21f, ink, true)
            add(content, "Repository and worktree identity come from the host.", 13f, muted)
            if (data.projects.isEmpty()) add(content, "No projects reported.", 15f, muted)
            for (item in data.projects.take(listLimit)) {
                val total = item.counts.values.sum()
                content.addView(actionRow(item.label, "${item.root}\n$total recorded tasks · ${item.pid}",
                    when { item.rootMissing -> "Checkout missing"; item.error != null -> "Unreadable"; else -> null },
                    if (item.rootMissing || item.error != null) urgent else muted) {
                    project = item.pid; clearWorkflow(); clearDetail(); listLimit = 40; render(true)
                })
                separator(content)
            }
            more(content, data.projects.size)
            return
        }
        content.addView(button("‹ All projects") { project = null; clearWorkflow(); clearDetail(); render(true) })
        add(content, current.label, 21f, ink, true)
        add(content, "${current.root}\nProject ${current.pid}", 13f, muted)
        current.error?.let { add(content, "Host reported: $it", 14f, urgent) }
        if (current.rootMissing) add(content, "Checkout missing; historical records only.", 14f, urgent)
        val activeWorkflow = workflow
        if (activeWorkflow == null) {
            val flows = data.workflows.filter { it.pid == current.pid }
            section(content, "Workflows")
            if (flows.isEmpty()) add(content, "No recorded workflows.", 14f, muted)
            for (flow in flows.take(listLimit)) {
                content.addView(actionRow(flow.name, "${flow.id} · ${flow.done} of ${flow.total} recorded steps done",
                    flow.exception?.let { attentionName(it) }, accent) {
                    clearWorkflow(); workflow = flow.id; clearDetail(); listLimit = 40; render(true)
                    loadWorkflow(WorkflowKey(flow.pid, flow.id))
                })
                separator(content)
            }
            more(content, flows.size)
        } else {
            content.addView(button("‹ All project tasks") { clearWorkflow(); clearDetail(); render(true) })
            val result = membership?.takeIf { it.key == currentWorkflow() }
            if (result == null) {
                section(content, "Recorded workflow steps")
                add(content, membershipIssue ?: "Reading complete membership from the host…", 14f, muted)
                return
            }
            section(content, result.name, "${result.key.id} · ${result.done} of ${result.total} recorded steps done")
            if (membershipStale) add(content, "Workflow membership stale. Refresh before selecting a missing overview step.", 14f, urgent)
            membershipIssue?.let { add(content, it, 14f, urgent) }
            section(content, "Recorded workflow steps", "${result.steps.size} members returned by the scoped workflow route")
            for (step in result.steps.take(listLimit)) {
                content.addView(actionRow(step.objective,
                    "${projectLabel(data, step.key)} · ${step.key.tid} · ${age(step.updated)}",
                    step.exception?.let { attentionName(it) } ?: (step.stage?.let { "Stage · $it" } ?: "Recorded step"),
                    muted) { showTask(step.key) })
                separator(content)
            }
            more(content, result.steps.size)
            return
        }
        val tasks = data.tasks.filter { it.key.pid == current.pid }
        section(content, "Tasks", "${tasks.size} tasks in current snapshot")
        if (tasks.isEmpty()) add(content, "No task records in the current snapshot.", 14f, muted)
        for (task in tasks.take(listLimit)) {
            content.addView(taskRow(data, task))
            separator(content)
        }
        more(content, tasks.size)
    }

    private fun renderConnection(content: LinearLayout) {
        add(content, "Execution host", 21f, ink, true)
        space(content, 8)
        add(content, client?.origin?.url ?: originText, 16f)
        add(content, "TLS verified · Read-only session", 13f, accent, true)
        section(content, "Workspace freshness")
        add(content, if (lastRefresh != null) "Last successful refresh: ${formatLocalTime(lastRefresh!!)}" else "No successful refresh yet.", 15f)
        add(content, if (stale) "Showing retained state from this session; it may be stale." else "Only foreground refresh; agent work remains on the host.", 14f, muted)
        section(content, "Scope")
        add(content, "${overview?.projects?.size ?: 0} selected projects. No mobile execution, provider access, logs or approval.", 15f)
        space(content, 18)
        content.addView(button("Disconnect") { disconnect("Disconnected. Restart Companion on the host for a new one-time code.") })
    }

    private fun showTask(key: TaskKey) {
        val scope = overview ?: return
        val scopedMembership = membership?.takeIf { !membershipStale && it.key == currentWorkflow() }
        if (key !in scope.allowedKeys && key !in scopedMembership?.allowedKeys.orEmpty()) {
            issue = "Refresh the scoped workflow membership before opening this step."
            render(false)
            return
        }
        if (selected != key) clearDetail()
        selected = key
        if (detail != null) detailStale = true
        render(true)
        loadDetail(key)
    }

    private fun clearDetail() {
        selected = null
        detail = null
        detailStale = false
        detailRefreshed = null
        detailIssue = null
    }

    private fun closeDetail() {
        clearDetail()
        render(true)
    }

    private fun field(content: LinearLayout, heading: String, value: String?) {
        if (value.isNullOrBlank()) return
        space(content, 9)
        add(content, heading, 12f, muted, true)
        add(content, value, 15f)
    }

    private fun makeDetail(): ScrollView = ScrollView(this).apply {
        detailScroll = this
        val content = column(16).apply { setBackgroundColor(surface) }
        addView(content, ViewGroup.LayoutParams(-1, -2))
        val key = selected
        val data = overview
        if (key == null || data == null) {
            add(content, "Select a task", 21f, ink, true)
            add(content, "Recorded verification and scope appear here.", 15f, muted)
            return@apply
        }
        if (wide) content.addView(button("Close detail") { closeDetail() })
        val previous = data.byKey[key]
        val item = detail?.takeIf { it.key == key }
        val name = item?.objective ?: previous?.objective ?: data.attention.firstOrNull { it.key == key }?.objective
            ?: membership?.steps?.firstOrNull { it.key == key }?.objective ?: key.tid
        val repo = data.byPid[key.pid]
        add(content, name, 21f, ink, true)
        space(content, 7)
        add(content, "${repo?.label ?: key.pid} · ${key.tid}", 14f, accent, true)
        add(content, "Project ${key.pid}\n${repo?.root.orEmpty()}", 13f, muted)
        if (detailStale || detailIssue != null) {
            space(content, 10)
            add(content, "Task detail stale · Last detail refresh ${detailRefreshed?.let(::formatLocalTime) ?: "not available"}",
                13f, urgent, true)
            detailIssue?.let { add(content, it, 14f, urgent) }
        }
        if (item == null) {
            space(content, 20)
            add(content, if (stale || detailIssue != null) "Task evidence unavailable until a successful detail refresh."
                else "Reading recorded evidence…", 15f, muted)
            return@apply
        }
        space(content, 13)
        add(content, stateName(item.state, item.needsHuman), 16f,
            if (item.exception in setOf("blocked", "failed", "runner_dead")) urgent else accent, true)
        item.exception?.let { add(content, attentionName(it), 14f, urgent) }
        section(content, "Verification and scope", "Recorded checks and scope evidence, not a live test run.")
        if (item.scopeViolations.isEmpty()) add(content, "No scope violations recorded.", 14f, muted)
        else {
            add(content, "${item.scopeViolations.size} scope violations recorded", 16f, urgent, true)
            item.scopeViolations.forEach { add(content, it, 14f, urgent) }
        }
        if (item.checks.isEmpty()) {
            space(content, 8)
            add(content, "No verification checks recorded. Quality not verified.", 15f, urgent, true)
        } else {
            val passed = item.checks.count { it.passed == true }
            space(content, 8)
            add(content, "$passed of ${item.checks.size} recorded checks passed", 15f,
                if (passed == item.checks.size) ink else urgent, true)
            item.checks.forEach { check ->
                space(content, 10)
                add(content, when (check.passed) { true -> "PASS (recorded)"; false -> "FAIL (recorded)"; null -> "No outcome" },
                    13f, if (check.passed == false) urgent else muted, true)
                add(content, check.command, 14f)
                check.error?.let { add(content, it, 13f, urgent) }
            }
        }

        section(content, "Task context")
        field(content, "Risk", item.risk)
        field(content, "Intent", item.kind)
        field(content, "Responsible member", item.member)
        field(content, "Agent (recorded)", item.agent)
        field(content, "External effect", item.effect)
        field(content, "Diagnosis", item.failure)
        if (item.needsHuman) {
            space(content, 9)
            add(content, "Human approval belongs on the execution host.", 14f, muted)
        }
        section(content, "Scope and changed files")
        field(content, "Scope assurance", item.scopeAssurance)
        field(content, "Workspace policy", item.workspacePolicy)
        field(content, "HEAD changed", if (item.headChanged) "Yes (recorded)" else "No recorded HEAD change")
        if (item.files.isEmpty()) field(content, "Changed files", "None recorded")
        else {
            field(content, "Changed files", "${item.files.size} recorded")
            item.files.forEach { add(content, it, 14f) }
        }
        field(content, "Diff statistics", item.stat)
        section(content, "Attempts", "${item.attemptsUsed} of ${item.maxAttempts} budget used")
        if (item.attempts.isEmpty()) add(content, "No attempts recorded.", 14f, muted)
        item.attempts.forEach { attempt ->
            field(content, "Attempt ${attempt.n} · ${attempt.kind.orEmpty()}",
                listOfNotNull(attempt.outcome ?: "No outcome", "Started: ${sampleTime(attempt.started)}",
                    "Ended: ${sampleTime(attempt.ended)}", attempt.exit?.let { "Exit $it" }).joinToString("\n"))
        }
        section(content, "Review history")
        if (item.reviews.isEmpty()) add(content, "No review decisions recorded.", 14f, muted)
        item.reviews.forEach {
            field(content, "${it.decision ?: "Recorded review"} · ${it.actor.orEmpty()}",
                listOfNotNull(sampleTime(it.time), it.notes).joinToString("\n"))
        }
        section(content, "Agent-reported summary", "Not independent verification.")
        add(content, item.final ?: "No agent summary recorded.", 15f, if (item.final == null) muted else ink)
        item.safeCommand?.let { command ->
            section(content, "Continue on host")
            add(content, "Inspect only, in the exact checkout shown above.", 14f, muted)
            add(content, command, 14f, accent, true)
            content.addView(button("Copy reference") {
                val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                clipboard.setPrimaryClip(ClipData.newPlainText("AOK read-only reference",
                    "Checkout: ${repo?.root.orEmpty()}\nCommand: $command"))
            })
        }
        space(content, 20)
    }
}
