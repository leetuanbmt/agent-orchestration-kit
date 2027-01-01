package dev.aok.companion

private fun failure(expected: Failure, op: () -> Unit) {
    try {
        op()
        error("Expected ${expected.name}")
    } catch (error: CompanionFailure) {
        check(error.kind == expected) { "Expected ${expected.name}, got ${error.kind.name}" }
    }
}

fun main() {
    val mode = readln()
    val endpoint = readln()
    val client = CompanionClient(Origin.parse(endpoint))
    when (mode) {
        "tls" -> {
            failure(Failure.TLS) { client.probe() }
            check(!client.paired)
            println("Native Kotlin transport JVM TLS negative: PASS")
        }
        "expiry" -> {
            val code = readln()
            client.probe()
            client.pair(code)
            check(client.paired)
            Thread.sleep(1500)
            failure(Failure.EXPIRED) { client.overview() }
            check(!client.paired)
            println("Native Kotlin transport JVM real server expiry / cookie clear: PASS")
        }
        "lost" -> {
            val code = readln()
            val key = TaskKey(readln(), "T0001")
            client.probe()
            client.pair(code)
            val before = client.overview()
            check(key in before.allowedKeys)
            println("READY_TO_REMOVE_FIXTURE_STATE")
            System.out.flush()
            check(readln() == "continue")
            failure(Failure.NOT_FOUND) { client.detail(key, before) }
            check(client.paired)
            val after = client.overview()
            check(key !in after.allowedKeys)
            println("Native Kotlin transport JVM real disappeared project / detail 404 / scope refresh: PASS")
        }
        "observer" -> {
            val code = readln()
            val pidOne = readln()
            val pidTwo = readln()
            val hiddenPid = readln()
            val keyOne = TaskKey(pidOne, "T0001")
            val keyTwo = TaskKey(pidTwo, "T0001")
            val hiddenKey = TaskKey(hiddenPid, "T0001")
            client.probe()
            failure(Failure.REJECTED) { client.pair("wrong-code") }
            check(!client.paired)
            client.pair(code)
            check(client.paired)
            val observed = client.overview()
            check(observed.byPid.keys == setOf(pidOne, pidTwo))
            val stepOne = TaskKey(pidTwo, "T0002")
            val stepTwo = TaskKey(pidTwo, "T0003")
            val workflowKey = WorkflowKey(pidTwo, "W0001")
            check(observed.allowedKeys == setOf(keyOne, keyTwo, stepOne, stepTwo))
            check(observed.workflowKeys == setOf(workflowKey))
            val workflow = client.workflow(workflowKey, observed)
            check(workflow.name == "Plan Android beta evidence")
            check(workflow.allowedKeys == setOf(stepOne, stepTwo))
            check(workflow.steps.map { it.objective } == listOf("Inspect workflow step 1", "Inspect workflow step 2"))
            // Simulate a bounded overview omitting workflow-only tasks: use
            // the actual independently retrieved complete membership.
            val bounded = observed.copy(tasks = observed.tasks.filter { it.key !in workflow.allowedKeys })
            check(runCatching { client.detail(stepTwo, bounded) }.isFailure)
            check(client.detail(stepTwo, bounded, workflow).objective == "Inspect workflow step 2")
            check(runCatching { client.workflow(WorkflowKey(hiddenPid, "W0001"), observed) }.isFailure)
            check(observed.byKey[keyOne]?.objective == "Inspect Android checkout alpha")
            check(observed.byKey[keyTwo]?.objective == "Inspect Android checkout beta")
            val first = client.detail(keyOne, observed)
            val second = client.detail(keyTwo, observed)
            check(first.key == keyOne && first.objective == "Inspect Android checkout alpha")
            check(second.key == keyTwo && second.objective == "Inspect Android checkout beta")
            check(first.state == "REVIEW" && second.state == "READY")
            check(first.attemptsUsed == 1 && second.attemptsUsed == 0)
            check(first.checks.isNotEmpty() && first.checks.all { it.passed == true })
            check(first.attempts.single().outcome == "ok")
            check(first.final?.contains("Fixture repaired exact sample") == true)
            check(first.files.any { it.contains("sample.py") })
            check(first.safeCommand == "aok result T0001" && second.safeCommand == null)
            check(observed.attention.any { it.key == keyOne && it.kind == "review_wait" })
            check(runCatching { client.detail(hiddenKey, observed) }.isFailure)
            check(client.overview().allowedKeys == observed.allowedKeys)
            client.disconnect()
            check(!client.paired)
            failure(Failure.CANCELLED) { client.overview() }
            val fresh = CompanionClient(Origin.parse(endpoint))
            fresh.probe()
            failure(Failure.REJECTED) { fresh.pair(code) }
            check(!fresh.paired)
            fresh.disconnect()
            println("Native Kotlin transport JVM real CLI pairing / exact dual-project task identity / scoped refusal / refresh / disconnect / used code: PASS")
        }
        else -> error("Unknown test mode")
    }
    client.disconnect()
    val valid = "bridge_session=" + "a".repeat(43)
    val flags = "; Secure; HttpOnly; SameSite=Strict; Path=/"
    check(CompanionClient.sessionCookie(listOf(valid + flags)) == valid)
    for (header in listOf(
        listOf(valid + "; HttpOnly; SameSite=Strict; Path=/"),
        listOf(valid + flags + "; Domain=example.org"),
        listOf(valid + flags + "; Max-Age=3600"),
        listOf(valid + flags, valid + flags),
        listOf("bridge_session=short" + flags)
    )) failure(Failure.PROTOCOL) { CompanionClient.sessionCookie(header) }
    println("Memory-only cookie contract controls 6/6 PASS")
}
