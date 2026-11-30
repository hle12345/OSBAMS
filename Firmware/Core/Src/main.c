/*
 * main.c — OSBAMS Firmware v4 (recoverable safety states)
 *
 * Layered flow (unchanged):
 *     main.c → Measurement Engine → Sensor Manager → I2C / INA228 / TC74
 *
 * WHAT CHANGED vs v3 (frozen decisions, see DESIGN_DECISIONS.md):
 *
 * 1. Fault() is no longer a while(1) dead end. A fault now: forces the
 *    load off via Load_EmergencyDisable(), transitions the controller to
 *    TEST_FAULT, reports over serial — and RETURNS. The main loop keeps
 *    running so it can stream telemetry, watch the E-stop, and accept the
 *    operator ACK. Recovery: ACK -> SELF_TEST -> re-run checks -> IDLE.
 *    A power cycle is only needed for catastrophic failures (watchdog
 *    reset, corrupt config), never for an ordinary operating fault.
 *
 * 2. E-stop (PA0, estop.c) polled every loop. Trip -> Load_EmergencyDisable()
 *    + TEST_ESTOP (distinct from FAULT). The PA0 path is MONITORING; the
 *    physical NC contact already cut the contactor coil in hardware.
 *
 * 3. When the load is commanded off, switched voltage on PC9 or a valid
 *    current reading above the off-current threshold latches a fault.
 *
 * 4. Operator ACK arrives over UART as the line "ACK". The ACK is GATED:
 *    ignored unless the controller is in TEST_FAULT or TEST_ESTOP, and
 *    for TEST_ESTOP additionally ignored until Estop_IsHealthy() (the
 *    mushroom is physically reset). SELF_TEST rechecks hardware and a fresh
 *    sample before clearing the latch and returning to IDLE.
 *
 * 5. Single tick source: tick.c. SysTick_Handler calls Tick_OnSysTick()
 *    only; the local g_tick_ms is gone.
 *
 * INTEGRATION NOTES (for merging into the real tree):
 *  - Requires the FIXED ina228.c/h (SHUNT_CAL /1e10 + freshness flag) and
 *    the FIXED load_driver.c (PC9 enabled, tick-based timeouts) — the
 *    2026-08 uploads still contained the old versions of both.
 *  - uart.h needs the UART2_TryReadByte() prototype (uart_rx_addition.c).
 */

#include "stm32l476xx.h"
#include "app_config.h"
#include "system_clock.h"
#include "osbams_status.h"
#include "sensor_manager.h"
#include "measurement.h"
#include "safety.h"
#include "test_controller.h"
#include "uart.h"
#include "protocol.h"
#include "acquisition_timer.h"
#include "watchdog.h"
#include "adc_safety.h"
#include "load_driver.h"
#include "estop.h"
#include "tick.h"
#include <stdio.h>
#include <string.h>
#include <stdint.h>

/* BOOT identifies the documented protocol-v1 flag map for this build. */
#define OSBAMS_FW_VERSION_STR  "0.9.0-dev4"

/* ── Globals ─────────────────────────────────────────────────────── */
static sensor_manager_t      g_sensors;
static measurement_context_t g_measure;
static safety_context_t      g_safety;

/* FIX: was a local `test_start_ms` in main()'s loop, set ONCE at boot and
 * never touched again -- so OSBAMS_MAX_TEST_DURATION_S measured "time
 * since boot", not "time since the current test started". A fixture
 * sitting in IDLE long enough could raise FAULT_MAX_DURATION with no
 * test running. Promoted to file scope so PollOperatorCommand()'s fresh
 * Safety_Evaluate() can read it too, and reset on the transition INTO
 * TEST_DISCHARGING (see the main loop) rather than only at boot. */
static uint32_t g_test_start_ms = 0;

static const safety_limits_t g_limits = {
    .max_temp_c10   = OSBAMS_DEFAULT_MAX_TEMP_C10,
    .min_voltage_mv = OSBAMS_DEFAULT_MIN_VOLTAGE_MV,
    .max_voltage_mv = OSBAMS_DEFAULT_MAX_VOLTAGE_MV,
    .max_current_ma = OSBAMS_DEFAULT_MAX_CURRENT_MA,
    .max_duration_s = OSBAMS_MAX_TEST_DURATION_S,
};

/* ── SysTick: sole increment site for the one tick counter ───────── */
void SysTick_Handler(void) { Tick_OnSysTick(); }
void TIM6_DAC_IRQHandler(void) { AcquisitionTimer_OnUpdate(); }

static void SysTick_Init(void) { SysTick_Config(SYSTICK_RELOAD); }

static void delay_ms(uint32_t ms)
{
    uint32_t start = Tick_GetMs();
    while (Tick_ElapsedMs(start) < ms);
}

/* ── LED ─────────────────────────────────────────────────────────── */
static void LED_Init(void)
{
    RCC->AHB2ENR |= RCC_AHB2ENR_GPIOAEN;
    GPIOA->MODER &= ~GPIO_MODER_MODE5;
    GPIOA->MODER |=  GPIO_MODER_MODE5_0;
}
static void LED_On(void)  { GPIOA->ODR |=  (1u << 5); }
static void LED_Off(void) { GPIOA->ODR &= ~(1u << 5); }

/* ── Fault handling: latch, disable, report, RETURN ──────────────── */
static void Fault(const char *reason)
{
    /* Hardware first: force the enable pin low with no waiting. The
     * confirming Load_Disable() check runs in the supervision below. */
    Load_EmergencyDisable();

    TestController_ProcessEvent(TEST_EVT_FAULT);

    char buf[80];
    size_t n = Protocol_EncodeFault(buf, sizeof(buf), reason);
    if (n) UART2_SendBytes((const uint8_t *)buf, (uint16_t)n);
    /* No while(1). The loop continues: telemetry, E-stop watch, ACK. */
}

static void EnterEstop(void)
{
    Load_EmergencyDisable();
    TestController_ProcessEvent(TEST_EVT_ESTOP);
    char buf[64];
    size_t n = Protocol_EncodeState(buf, sizeof(buf), TEST_ESTOP);
    if (n) UART2_SendBytes((const uint8_t *)buf, (uint16_t)n);
}

/* ── Boot / recovery self-test (shared by both paths) ────────────── */
/* Boot uses probed channel health. ACK checks validity on its fresh sample. */
static bool RunSelfChecks(bool check_cached_health)
{
    Estop_Poll();
    if (!Estop_IsHealthy())               return false;

    /* Give offline channels a chance to recover before the check. */
    SensorManager_AttemptRecovery(&g_sensors);
    if (check_cached_health &&
        (SensorManager_GetHealth(&g_sensors, SENSOR_CH_BUS_VOLTAGE) != SENSOR_HEALTH_ONLINE ||
         SensorManager_GetHealth(&g_sensors, SENSOR_CH_CURRENT) != SENSOR_HEALTH_ONLINE ||
         SensorManager_GetHealth(&g_sensors, SENSOR_CH_TEMP_PACK) != SENSOR_HEALTH_ONLINE))
        return false;

    /* Verify that PC9 no longer indicates switched voltage after the
     * command to drive load enable low. */
    if (Load_IsEnabled())                 return false;
    if (Load_Disable() == OSBAMS_STATUS_LOAD_STUCK) return false;

    return true;
}

static bool SwitchedVoltageWhileOff(void)
{
    bool present;
    return !Load_IsEnabled() &&
        Load_ReadSwitchedVoltagePresent(&present) == OSBAMS_STATUS_OK && present;
}

typedef struct {
    fault_code_t safety_fault;
    const char *load_fault;
} sample_evaluation_t;

static sample_evaluation_t AcquireAndEvaluate(void)
{
    uint64_t ts_us = (uint64_t)Tick_GetMs() * 1000ULL;
    Measurement_Acquire(&g_measure, ts_us);
    const measurement_sample_t *s = &g_measure.latest;
    uint32_t elapsed_s = Tick_ElapsedMs(g_test_start_ms) / 1000;
    sample_evaluation_t result = {
        .safety_fault = Safety_Evaluate(&g_safety, &g_limits, s, elapsed_s)
    };
    if (SwitchedVoltageWhileOff())
        result.load_fault = "SWITCHED_VOLTAGE_PRESENT";
    else if (!(s->flags & (1U << SENSOR_CH_CURRENT)) &&
             Load_ConfirmOffByCurrent(s->current_ma) == OSBAMS_STATUS_LOAD_STUCK)
        result.load_fault = "LOAD_OFF_CURRENT";
    return result;
}

/* ── Operator command input: reads "ACK" line, gated by state ────── */
/*
 * FIX: previously called Safety_Acknowledge() (clearing the latch)
 * BEFORE RunSelfChecks(), and RunSelfChecks() only checks sensor HEALTH
 * (is the chip answering?) and Estop/contactor STATE — it never
 * re-evaluates actual voltage/current/temperature against thresholds.
 * A persistent condition (e.g. a pack still sitting at 45 V) would clear
 * the latch, pass the health checks, reach IDLE, and only re-fault on
 * the NEXT periodic acquisition — a window where the system reports IDLE
 * while still genuinely out of limits.
 *
 * Fixed order: keep the OLD fault latched through SELF_TEST, acquire a
 * FRESH sample, run Safety_Evaluate() against it, and only clear the old
 * latch + proceed to IDLE if that fresh evaluation itself reports
 * FAULT_NONE and a final E-stop poll is healthy.
 */
static void PollOperatorCommand(bool *ack_pending)
{
    static char    cmd[16];
    static uint8_t cmd_len = 0;
    static bool    discard_line = false;

    uint8_t b;
    while (UART2_TryReadByte(&b)) {
        if (b == '\n' || b == '\r') {
            cmd[cmd_len] = '\0';
            uint8_t had = discard_line ? 0 : cmd_len;
            cmd_len = 0;
            discard_line = false;
            if (had == 0) continue;

            if (strcmp(cmd, "ACK") == 0) {
                test_state_t st = TestController_GetState();
                if (st != TEST_FAULT && st != TEST_ESTOP) continue;

                /* E-stop ACK gate: mushroom must be physically reset. */
                Estop_Poll();
                if (st == TEST_ESTOP && !Estop_IsHealthy()) {
                    UART2_SendString("OSBAMS,NACK,ESTOP_STILL_TRIPPED\r\n");
                    continue;
                }

                *ack_pending = true;
            }
            /* Unknown commands ignored in v1; command set grows via
             * protocol.c, not ad-hoc strings here. */
        } else if (!discard_line) {
            if (cmd_len < sizeof(cmd) - 1)
                cmd[cmd_len++] = (char)b;
            else
                discard_line = true; /* Ignore the remainder through CR or LF. */
        }
    }
}

/* Reading INA228 diagnostics clears CNVRF. Leave time for a complete
 * conversion (3 x 1052 us x 16, about 51 ms), plus timing margin. */
#define ACK_CONVERSION_GUARD_MS 100U

static bool ProcessPendingAck(bool *pending, bool sample_due, sample_evaluation_t *result)
{
    if (!*pending || (!sample_due && AcquisitionTimer_MsUntilDue() <= ACK_CONVERSION_GUARD_MS))
        return false;

    bool checks_ok = RunSelfChecks(false);
    /* Recovery and contactor checks can themselves run up to the deadline. */
    if (checks_ok && !sample_due && AcquisitionTimer_MsUntilDue() <= ACK_CONVERSION_GUARD_MS)
        return false;

    *pending = false;
    TestController_ProcessEvent(TEST_EVT_ACK_FAULT);
    if (checks_ok)
        *result = AcquireAndEvaluate();

    /* A trip during recovery takes priority over the fresh evaluation. */
    Estop_Poll();
    if (Estop_IsTripped()) {
        EnterEstop();
    } else if (!checks_ok) {
        Fault("SELFTEST_RECHECK");
    } else if (result->load_fault || result->safety_fault != FAULT_NONE) {
        Fault(result->load_fault ? result->load_fault : "SELFTEST_RECHECK");
    } else {
        Safety_Acknowledge(&g_safety);
        TestController_ProcessEvent(TEST_EVT_PRECHECK_PASS);
        char sb[64];
        size_t n = Protocol_EncodeState(sb, sizeof(sb), TEST_IDLE);
        if (n) UART2_SendBytes((const uint8_t *)sb, (uint16_t)n);
    }
    return checks_ok;
}

/* ── Report sensor health at boot ────────────────────────────────── */
static void ReportSensorHealth(void)
{
    char buf[96];
    for (int ch = 0; ch < SENSOR_CH_COUNT; ch++) {
        sensor_health_t h = SensorManager_GetHealth(&g_sensors,
                                                     (sensor_channel_t)ch);
        snprintf(buf, sizeof(buf), "OSBAMS,SENSOR,%s,%s\r\n",
                 SensorManager_ChannelName((sensor_channel_t)ch),
                 SensorManager_HealthName(h));
        UART2_SendString(buf);
    }
}

/* ── Main ────────────────────────────────────────────────────────── */
int main(void)
{
    /* 1. Clock first */
    SystemClock_Config_80MHz();
    SysTick_Init();

    reset_cause_t reset_cause = Watchdog_GetResetCause();
    (void)reset_cause;   /* reported below once UART is up */

    /* 2. Basic I/O — E-stop sense and load driver come up before anything
     * that could energize hardware, so their fail-safe defaults hold. */
    LED_Init();
    UART2_Init();
    Load_Init();          /* PC8 low + PC9 input before all else */
    Estop_Init();         /* PA0 input, no pull */
    LED_On();

    {
        char boot[64];
        size_t bn = Protocol_EncodeBoot(boot, sizeof(boot), OSBAMS_FW_VERSION_STR);
        if (bn) UART2_SendBytes((const uint8_t *)boot, (uint16_t)bn);
    }
    delay_ms(50);

    /* 3. Test controller */
    TestController_Init();
    TestController_ProcessEvent(TEST_EVT_INIT_DONE);   /* BOOT -> SELF_TEST */

    /* 4. Sensor Manager */
    osbams_status_t sensor_st = SensorManager_Init(&g_sensors);

    AdcSafety_Init();
    AcquisitionTimer_Init(OSBAMS_SAMPLE_PERIOD_MS);
    AcquisitionTimer_Start();
    Watchdog_Init(OSBAMS_SAMPLE_PERIOD_MS * 4U);
    ReportSensorHealth();

    /* 5/6. Measurement + Safety */
    Measurement_Init(&g_measure, &g_sensors);
    Safety_Init(&g_safety);

    /* 7. Boot self-test: sensor init result + the shared checks. Failure
     * latches FAULT but no longer hangs the MCU — telemetry and the ACK
     * path stay alive so the operator can see why and recover. */
    if (sensor_st != OSBAMS_STATUS_OK) {
        Fault("SENSOR_INIT");
    } else if (!RunSelfChecks(true)) {
        Fault("SELFTEST_BOOT");
    } else {
        TestController_ProcessEvent(TEST_EVT_PRECHECK_PASS);
        UART2_SendString("OSBAMS,STATE,IDLE\r\n");
    }
    LED_Off();

    /* 8. Main loop */
    uint32_t last_recovery_ms = 0;
    uint32_t frame_sequence = 0;
    bool ack_pending = false;
    g_test_start_ms = Tick_GetMs();     /* boot-time value; reset again on
                                          * entering DISCHARGING below */
    test_state_t prev_state = TestController_GetState();

    while (1)
    {
        test_state_t state = TestController_GetState();

        /* FIX: reset the test-duration clock on the transition INTO
         * DISCHARGING, not just once at boot. See g_test_start_ms's
         * declaration comment.
         * HONEST CAVEAT: main.c does not yet drive TEST_EVT_START anywhere
         * (that's the separate, larger "main.c doesn't implement the
         * actual discharge-test control loop" gap — Load_Enable() is
         * never called here either). So this transition is currently
         * unreachable in practice; it's here so the timer logic is
         * correct and ready the moment that control loop gets built,
         * rather than being a second bug discovered later. */
        if (state == TEST_DISCHARGING && prev_state != TEST_DISCHARGING) {
            g_test_start_ms = Tick_GetMs();
        }
        prev_state = state;

        /* Heartbeat: solid in FAULT/E_STOP, blink otherwise */
        if (state == TEST_FAULT || state == TEST_ESTOP) LED_On();
        else if ((Tick_GetMs() % 1000) < 50) LED_On(); else LED_Off();

        /* ── E-stop: every iteration, before anything else ────────── */
        Estop_Poll();
        if (Estop_IsTripped()) ack_pending = false;
        if (Estop_IsTripped() && state != TEST_ESTOP) {
            EnterEstop();
            state = TEST_ESTOP;
        }

        /* Supervise PC9 even between acquisitions. */
        if (state != TEST_FAULT && state != TEST_ESTOP && SwitchedVoltageWhileOff())
            Fault("SWITCHED_VOLTAGE_PRESENT");

        /* ── Operator commands (ACK) ──────────────────────────────── */
        PollOperatorCommand(&ack_pending);
        bool sample_due = AcquisitionTimer_SampleDue();
        sample_evaluation_t result;
        bool ack_acquired = ProcessPendingAck(&ack_pending, sample_due, &result);
        state = TestController_GetState();   /* ACK may have changed it */

        /* ── Periodic sensor recovery (unchanged) ─────────────────── */
        if (Tick_ElapsedMs(last_recovery_ms) >= 10000) {
            last_recovery_ms = Tick_GetMs();
            SensorManager_AttemptRecovery(&g_sensors);
        }

        /* ── Deterministic acquisition ────────────────────────────── */
        if (!sample_due && !ack_acquired) {
            Watchdog_Refresh();
            continue;
        }
        if (sample_due) Watchdog_ReportHeartbeat(WD_ACQUISITION_HEARTBEAT);

        if (!ack_acquired) result = AcquireAndEvaluate();

        const measurement_sample_t *s = &g_measure.latest;

        /* Consume the evaluation from this acquisition, including in FAULT/E_STOP. */
        fault_code_t fault = result.safety_fault;
        Watchdog_ReportHeartbeat(WD_SAFETY_HEARTBEAT);
        Watchdog_ReportHeartbeat(WD_CONTROLLER_HEARTBEAT);

        if (result.load_fault && state != TEST_FAULT && state != TEST_ESTOP) {
            Fault(result.load_fault);
        } else if (fault != FAULT_NONE && g_safety.fault_latched
                   && state != TEST_FAULT && state != TEST_ESTOP) {
            char fb[32];
            snprintf(fb, sizeof(fb), "FAULT_%d", (int)fault);
            Fault(fb);
            state = TEST_FAULT;
        }

        /* ── Telemetry frame (CRC-protected, carries the state name) ── */
        char frame[PROTOCOL_FRAME_MAX];
        uint16_t flags = Protocol_TelemetryFlags(s, fault, result.load_fault != NULL);
        size_t n = Protocol_EncodeData(frame, sizeof(frame), s,
                                       TestController_GetState(), ++frame_sequence, flags);
        if (n) UART2_SendBytes((const uint8_t *)frame, (uint16_t)n);
    }
}
