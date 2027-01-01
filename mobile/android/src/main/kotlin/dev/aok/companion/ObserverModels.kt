package dev.aok.companion

import org.json.JSONArray
import org.json.JSONObject

private fun JSONObject.text(key: String): String? =
    if (isNull(key)) null else opt(key) as? String
private fun JSONObject.objects(key: String): List<JSONObject> =
    (getJSONArray(key)).let { array -> List(array.length()) { array.getJSONObject(it) } }
private fun JSONObject.strings(key: String): List<String> =
    getJSONArray(key).let { a -> List(a.length()) { a.getString(it) } }
private fun JSONObject.time(key: String): Double? =
    (opt(key) as? Number)?.toDouble()?.takeIf { it.isFinite() && it >= 0 }
private fun JSONObject.integer(key: String): Int =
    getInt(key).also { require(it >= 0) }
private fun JSONObject.bool(key: String): Boolean? =
    opt(key) as? Boolean
private val pidPattern = Regex("[0-9a-f]{12}")
private val taskPattern = Regex("T[0-9]{4,}")
private val workflowPattern = Regex("W[0-9]{4,}")

internal data class TaskKey(val pid: String, val tid: String) {
    init {
        require(pidPattern.matches(pid) && taskPattern.matches(tid))
    }
}

internal data class WorkflowKey(val pid: String, val id: String) {
    init { require(pidPattern.matches(pid) && workflowPattern.matches(id)) }
}

internal data class Project(
    val pid: String, val name: String, val root: String, val branch: String?,
    val rootMissing: Boolean, val error: String?, val counts: Map<String, Int>
) {
    val label: String get() = listOf(name, branch).filterNotNull().joinToString(" · ")
    companion object {
        fun parse(value: JSONObject): Project {
            val pid = value.getString("pid")
            require(pidPattern.matches(pid))
            val counters = value.getJSONObject("counts")
            return Project(pid, value.getString("name"), value.getString("root"), value.text("branch"),
                value.getBoolean("root_missing"), value.text("error"),
                counters.keys().asSequence().associateWith { counters.integer(it) })
        }
    }
}

internal data class Task(
    val key: TaskKey, val objective: String, val state: String, val stage: String?,
    val exception: String?, val reason: String?, val needsHuman: Boolean,
    val updated: Double?, val workflow: String?, val orphaned: Boolean
) {
    companion object {
        fun parse(value: JSONObject) = Task(
            TaskKey(value.getString("pid"), value.getString("task_id")), value.getString("objective"),
            value.getString("state"), value.text("stage"), value.text("exception"), value.text("reason"),
            value.getBoolean("needs_human"), value.time("updated_at"), value.text("workflow_id")
                ?.also { require(workflowPattern.matches(it)) }, value.getBoolean("orphaned"))
    }
}

internal data class Attention(val key: TaskKey, val kind: String, val objective: String, val reason: String?, val since: Double?) {
    companion object {
        fun parse(value: JSONObject) = Attention(TaskKey(value.getString("pid"), value.getString("task_id")),
            value.getString("kind"), value.getString("objective"), value.text("reason"), value.time("since"))
    }
}

internal data class Runner(val key: TaskKey, val stage: String?, val started: Double?) {
    companion object {
        fun parse(value: JSONObject) = Runner(TaskKey(value.getString("pid"), value.getString("task_id")),
            value.text("stage"), value.time("started_at"))
    }
}

internal data class Workflow(val pid: String, val id: String, val name: String, val stage: String?,
    val exception: String?, val done: Int, val total: Int) {
    companion object {
        fun parse(value: JSONObject) = Workflow(value.getString("pid"), value.getString("id"),
            value.getString("name"), value.text("stage"), value.text("exception"),
            value.integer("done"), value.integer("total"))
    }
}

internal data class Overview(val generated: Double, val projects: List<Project>, val tasks: List<Task>,
    val attention: List<Attention>, val running: List<Runner>, val workflows: List<Workflow>) {
    val byPid = projects.associateBy { it.pid }
    val byKey = tasks.associateBy { it.key }
    val workflowKeys = workflows.map { WorkflowKey(it.pid, it.id) }.toSet()
    // Attention may reference an authorized task outside the bounded overview task list.
    val allowedKeys = (tasks.map { it.key } + attention.map { it.key } + running.map { it.key }).toSet()

    companion object {
        fun parse(raw: String): Overview {
            val data = JSONObject(raw)
            require(data.bool("actions") == false && data.getJSONArray("accounts").length() == 0)
            val projects = data.objects("projects").map(Project::parse)
            val tasks = data.objects("tasks").map(Task::parse)
            val attention = data.objects("attention").map(Attention::parse)
            val running = data.objects("running").map(Runner::parse)
            val requests = data.objects("requests").map(Workflow::parse)
            val pids = projects.map { it.pid }.toSet()
            require(pids.size == projects.size && tasks.map { it.key }.toSet().size == tasks.size)
            require((tasks.map { it.key } + attention.map { it.key } + running.map { it.key }).all { it.pid in pids })
            require(requests.all { it.pid in pids && (workflowPattern.matches(it.id) || taskPattern.matches(it.id)) })
            return Overview(requireNotNull(data.time("generated_at")), projects, tasks, attention, running,
                requests.filter { workflowPattern.matches(it.id) })
        }
    }
}

internal data class RecordedCheck(val command: String, val passed: Boolean?, val error: String?)
internal data class RecordedAttempt(val n: Int, val kind: String?, val outcome: String?, val started: Double?, val ended: Double?, val exit: Int?)
internal data class RecordedReview(val decision: String?, val actor: String?, val notes: String?, val time: Double?)

internal data class TaskDetail(val key: TaskKey, val objective: String, val state: String, val stage: String?,
    val exception: String?, val kind: String?, val risk: String?, val member: String?, val agent: String?,
    val needsHuman: Boolean, val failure: String?, val effect: String?, val scopeAssurance: String?,
    val workspacePolicy: String?, val headChanged: Boolean, val files: List<String>, val stat: String?,
    val checks: List<RecordedCheck>, val scopeViolations: List<String>, val final: String?,
    val attemptsUsed: Int, val maxAttempts: Int, val attempts: List<RecordedAttempt>, val reviews: List<RecordedReview>,
    val safeCommand: String?) {
    companion object {
        fun parse(key: TaskKey, raw: String): TaskDetail {
            val data = JSONObject(raw)
            require(data.getString("task_id") == key.tid)
            val status = data.optJSONObject("external_effect")?.text("status")
            // Only existing read-only result suggestions, never approve/resume/cancel.
            val command = data.text("command")?.takeIf { it == "aok result ${key.tid}" }
            val files = data.getJSONArray("files").let { array ->
                List(array.length()) { index ->
                    when (val item = array.get(index)) {
                        is String -> item
                        is JSONObject -> listOfNotNull(item.text("status"), item.text("path") ?: item.text("file"))
                            .joinToString(" ").ifBlank { "Unrecognized file record" }
                        else -> "Unrecognized file record"
                    }
                }
            }
            return TaskDetail(key, data.getString("objective"), data.getString("state"), data.text("stage"),
                data.text("exception"), data.text("kind"), data.text("risk_level"), data.text("member"),
                data.text("agent"), data.getBoolean("needs_human"), data.text("failure"), status,
                data.text("scope_assurance"), data.text("workspace_policy"), data.getBoolean("head_changed"),
                files, data.text("stat"),
                data.objects("checks").map { RecordedCheck(it.text("command") ?: "Recorded check", it.bool("passed"), it.text("error")) },
                data.strings("scope_violations"), data.text("final")?.takeIf { it.isNotBlank() }, data.integer("attempts_used"), data.integer("max_attempts"),
                data.objects("attempts").map { RecordedAttempt(it.integer("n"), it.text("kind"), it.text("outcome"),
                    it.time("started_at"), it.time("ended_at"), (it.opt("exit_code") as? Number)?.toInt()) },
                data.objects("reviews").map { RecordedReview(it.text("decision"), it.text("actor"), it.text("notes"), it.time("ts")) },
                command)
        }
    }
}


internal data class WorkflowStep(val key: TaskKey, val objective: String, val stage: String?,
    val exception: String?, val updated: Double?)

internal data class WorkflowDetail(val key: WorkflowKey, val name: String, val done: Int,
    val total: Int, val steps: List<WorkflowStep>) {
    val allowedKeys = steps.map { it.key }.toSet()
    companion object {
        fun parse(key: WorkflowKey, raw: String): WorkflowDetail {
            val data = JSONObject(raw)
            require(data.getString("pid") == key.pid && data.getString("id") == key.id)
            val steps = data.objects("tasks").map {
                WorkflowStep(TaskKey(key.pid, it.getString("task_id")), it.getString("objective"),
                    it.text("stage"), it.text("exception"), it.time("updated_at"))
            }
            require(steps.map { it.key }.toSet().size == steps.size)
            return WorkflowDetail(key, data.getString("name"), data.integer("done"), data.integer("total"), steps)
        }
    }
}
