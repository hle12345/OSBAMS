/* Exercise the real firmware entry point with scripted peripheral I/O. */
#include <assert.h>
#include <setjmp.h>
#include <stdio.h>
#include "ina228.h"
#include "i2c_bus.h"
#include "tc74.h"

#define main Firmware_Main
#include "../Core/Src/main.c"
#undef main

GPIO_TypeDef host_gpioa, host_gpioc;
RCC_TypeDef host_rcc;
TIM_TypeDef host_tim6;

enum {
    ESTOP, EARLY_ACK, OFF_CURRENT_AFTER_ACK, ACK, STALE, TEMP_NOT_READY, FEEDBACK_AND_ADC_FAIL,
    CURRENT_IO_FAIL, POWER_IO_FAIL, OVERTEMP, ACK_HIGH, ACK_CLEAR, HIGH_CURRENT,
    CURRENT_LOST, MATHOF, TRIM_INVALID, SUB_MILLIAMP, SUB_POSITIVE, TEMP_NOT_FITTED,
    FRAME_COUNT
};

static unsigned phase, command_pos;
static uint32_t now_ms;
static uint32_t next_tick_ms = 500;
static bool ack_rejected, ack_conversion_read;
static bool identified_flag_map, idle_on_bad_ack, off_current_fault_at_tick;
static bool near_deadline, healthy_tick, conversion_ready;
static unsigned near_tick_reads;
static enum { NORMAL, RETRIP_HEALTHY, RETRIP_FAULT, OVERLONG_ACK } recovery_case;
static bool idle_during_recovery, estop_during_recovery;
static jmp_buf frames_complete;
static char frames[FRAME_COUNT][PROTOCOL_FRAME_MAX];

void SystemClock_Config_80MHz(void) {}
uint32_t SysTick_Config(uint32_t ticks) { (void)ticks; return 0; }
void Tick_OnSysTick(void) { now_ms++; }
uint32_t Tick_GetMs(void) { return now_ms; }
uint32_t Tick_ElapsedMs(uint32_t since)
{
    if (now_ms < 50U) Tick_OnSysTick(); /* advance the boot delay */
    return now_ms - since;
}

reset_cause_t Watchdog_GetResetCause(void) { return RESET_CAUSE_POWER_ON; }
osbams_status_t Watchdog_Init(uint32_t timeout) { (void)timeout; return OSBAMS_STATUS_OK; }
void Watchdog_ReportHeartbeat(watchdog_heartbeat_t task) { (void)task; }

/* Advance the fixture after each loop, including polls with no DATA frame. */
static void begin_phase(void)
{
    if (phase == FRAME_COUNT || (near_deadline && phase == ACK) ||
        ((recovery_case == RETRIP_HEALTHY || recovery_case == RETRIP_FAULT) &&
         phase == OFF_CURRENT_AFTER_ACK) ||
        (recovery_case == OVERLONG_ACK && phase == STALE))
        longjmp(frames_complete, 1);
    command_pos = 0;
    now_ms = phase == ESTOP ? 500U : phase == EARLY_ACK ? 600U : phase * 500U;
    if (near_deadline && phase == EARLY_ACK) {
        now_ms = 999U;
        conversion_ready = true; /* One conversion completes before the ACK. */
    }
    GPIOA->IDR = phase == ESTOP ? 1U : 0U;
    GPIOC->IDR = 1U << 9;
    TIM6->CNT = (now_ms % 500U) * 10U; /* 100 us per timer count */
    if (now_ms >= next_tick_ms) {
        next_tick_ms += 500U;
        TIM6->SR |= TIM_SR_UIF;
        TIM6_DAC_IRQHandler();
    }
    if (phase == FEEDBACK_AND_ADC_FAIL) GPIOC->IDR = 0;
    if (phase == TEMP_NOT_FITTED)
        SensorManager_SetNotFitted(&g_sensors, SENSOR_CH_TEMP_PACK);
}

osbams_status_t Watchdog_Refresh(void)
{
    if (near_deadline && phase == EARLY_ACK) {
        assert(TestController_GetState() == TEST_ESTOP);
        assert(conversion_ready);
    }
    ++phase;
    begin_phase();
    return OSBAMS_STATUS_OK;
}

/* Any call to an actuation API from the application fails immediately. */
osbams_status_t __wrap_Load_Enable(void)
{
    assert(!"firmware called Load_Enable");
    return OSBAMS_STATUS_NOT_SUPPORTED;
}

osbams_status_t __wrap_Load_SetCurrent_mA(uint32_t current)
{
    (void)current;
    assert(!"firmware called Load_SetCurrent_mA");
    return OSBAMS_STATUS_NOT_SUPPORTED;
}

void UART2_Init(void) {}

bool UART2_TryReadByte(uint8_t *byte)
{
    const char *command = phase == ESTOP ? "START\nACK\n" :
        (phase == EARLY_ACK || phase == ACK || phase == ACK_HIGH || phase == ACK_CLEAR) ? "ACK\n" : "";
    if (recovery_case == OVERLONG_ACK) {
        /* Overflow in one poll, then deliver the apparent ACK in the next. */
        if (phase == EARLY_ACK) command = "XXXXXXXXXXXXXXXX";
        if (phase == OFF_CURRENT_AFTER_ACK) command = "ACK\r\n";
    }
    if (command[command_pos] == '\0') return false;
    *byte = (uint8_t)command[command_pos++];
    return true;
}

void UART2_SendString(const char *line)
{
    if (strcmp(line, "OSBAMS,STATE,IDLE\r\n") == 0) begin_phase(); /* boot complete */
    if (strcmp(line, "OSBAMS,NACK,ESTOP_STILL_TRIPPED\r\n") == 0)
        ack_rejected = true;
}

void UART2_SendBytes(const uint8_t *bytes, uint16_t length)
{
    const char boot[] = "OSBAMS,BOOT,0.9.0-dev4,1\r\n";
    const char idle[] = "OSBAMS,STATE,IDLE\r\n";
    const char estop[] = "OSBAMS,STATE,E_STOP\r\n";
    const char off_current[] = "OSBAMS,FAULT,LOAD_OFF_CURRENT\r\n";
    if (now_ms == 1000 && length == sizeof(off_current)-1 && !memcmp(bytes, off_current, length))
        off_current_fault_at_tick = true;
    if (length == sizeof(boot)-1 && !memcmp(bytes, boot, length))
        identified_flag_map = true;
    if (phase == ACK_HIGH && length == sizeof(idle)-1 && !memcmp(bytes, idle, length))
        idle_on_bad_ack = true;
    if (phase == EARLY_ACK || phase == OFF_CURRENT_AFTER_ACK) {
        if (length == sizeof(idle)-1 && !memcmp(bytes, idle, length))
            idle_during_recovery = true;
        if (length == sizeof(estop)-1 && !memcmp(bytes, estop, length))
            estop_during_recovery = true;
    }
    if (length < 9 || memcmp(bytes, "OSBAMS,1,", 9) != 0) return;
    assert(length < sizeof(frames[phase]));
    assert(!Load_IsEnabled());
    assert(GPIOC->BSRR == (1U << (8 + 16))); /* PC8 drive-low write */
    memcpy(frames[phase++], bytes, length);
    begin_phase();
}

osbams_status_t AdcSafety_Init(void) { return OSBAMS_STATUS_OK; }
osbams_status_t AdcSafety_ReadVoltage_mV(int32_t *voltage)
{
    if (phase == FEEDBACK_AND_ADC_FAIL) return OSBAMS_STATUS_TIMEOUT;
    *voltage = 40000;
    if (recovery_case == RETRIP_HEALTHY || recovery_case == RETRIP_FAULT) {
        if (phase == ESTOP) *voltage = 0; /* Latch a fault before ACK. */
        if (phase == EARLY_ACK) {
            GPIOA->IDR |= 1U; /* Trip during the fresh recovery acquisition. */
            if (recovery_case == RETRIP_FAULT) *voltage = 0;
        }
    }
    return OSBAMS_STATUS_OK;
}

bool AdcSafety_Disagrees(int32_t ina, int32_t adc) { return ina != adc; }

void I2C1_Init(void) {}
osbams_status_t I2C1_RecoverBus(void) { return OSBAMS_STATUS_OK; }

osbams_status_t I2C1_WriteReg(uint8_t addr, uint8_t reg, const uint8_t *data, uint8_t len)
{
    assert(addr == INA228_I2C_ADDR && len == 2);
    (void)reg;
    (void)data;
    return OSBAMS_STATUS_OK;
}

osbams_status_t I2C1_ReadReg(uint8_t addr, uint8_t reg, uint8_t *data, uint8_t len)
{
    uint32_t value;
    if (addr == TC74_I2C_ADDR) {
        assert(len == 1 && reg <= 1);
        bool ready = phase != TEMP_NOT_READY;
        *data = reg == 1 ? (ready ? 0x40 : 0x00) : (phase == OVERTEMP ? 60 : ready ? 25 : 59);
        return OSBAMS_STATUS_OK;
    }

    assert(addr == INA228_I2C_ADDR);
    switch (reg) {
        case INA228_REG_MFR_ID: value = 0x5449; break;
        case INA228_REG_DEV_ID: value = 0x2280; break;
        case INA228_REG_DIAG_ALRT:
            if (near_deadline && (phase == EARLY_ACK || phase == OFF_CURRENT_AFTER_ACK)) {
                value = conversion_ready ? 3 : 1;
                conversion_ready = false; /* No new conversion between 999 and 1000 ms. */
                if (now_ms == 1000U) ++near_tick_reads;
                break;
            }
            value = phase == MATHOF ? 0x203 :
                    phase == TRIM_INVALID ? 0x002 :
                    phase == STALE || (phase == ACK && ack_conversion_read) ? 1 : 3;
            if (phase == ACK) ack_conversion_read = true;
            break;
        case INA228_REG_VBUS: value = 0x320000; break;  /* 40000 mV */
        case INA228_REG_CURRENT:
            if (phase == CURRENT_IO_FAIL || phase == CURRENT_LOST) return OSBAMS_STATUS_NACK;
            value = phase == SUB_MILLIAMP ? 0xFFFF60 :
                    phase == SUB_POSITIVE ? 0xA0 :
                    (phase == HIGH_CURRENT || phase == ACK_HIGH ||
                     (phase == OFF_CURRENT_AFTER_ACK && !healthy_tick)) ? 0x80000 :
                    phase == STALE ? 0 : 0xFFAD80; /* -50 mA or -10 LSB */
            break;
        case INA228_REG_POWER:
            if (phase == POWER_IO_FAIL) return OSBAMS_STATUS_NACK;
            value = (phase == SUB_MILLIAMP || phase == SUB_POSITIVE) ? 128 : 0x004002;
            break;
        default: return OSBAMS_STATUS_NOT_SUPPORTED;
    }
    for (unsigned i = len; i > 0; --i) {
        data[i - 1] = (uint8_t)value;
        value >>= 8;
    }
    return OSBAMS_STATUS_OK;
}

static void check_frame_bounds(void)
{
    const char expected[] = "OSBAMS,1,42,1500,41820,3000,125460,250,0,DISCHARGING,A1A4\r\n";
    measurement_sample_t sample = {
        .timestamp_us = 1500999, .sensor_voltage_mv = 41820,
        .current_ma = 3000, .power_mw = 125460, .pack_temp_c10 = 250,
        .accumulated_ma_ms = 3600000000LL, .accumulated_mw_ms = 3600000000LL,
    };
    char frame[sizeof(expected) + 1];
    memset(frame, '!', sizeof(frame));

    assert(Protocol_Crc16((const uint8_t *)"123456789", 9) == 0x29B1);
    assert(Protocol_EncodeData(frame, sizeof(expected) - 1, &sample, TEST_DISCHARGING, 42, 0) == 0);
    assert(frame[sizeof(expected) - 1] == '!');
    assert(Protocol_EncodeData(frame, sizeof(expected), &sample, TEST_DISCHARGING, 42, 0)
           == sizeof(expected) - 1);
    assert(strcmp(frame, expected) == 0); /* v1 omits unqualified counters */
    assert(frame[sizeof(expected)] == '!');
}

static bool check_recovery_preserves_unfitted_channel(void)
{
    sensor_reading_t reading;
    SensorManager_SetNotFitted(&g_sensors, SENSOR_CH_BUS_VOLTAGE);
    phase = CURRENT_IO_FAIL;
    for (unsigned i = 0; i < SENSOR_FAIL_THRESHOLD; ++i)
        SensorManager_ReadAll(&g_sensors, &reading);
    assert(SensorManager_GetHealth(&g_sensors, SENSOR_CH_CURRENT) == SENSOR_HEALTH_OFFLINE);

    phase = ACK_CLEAR;
    assert(SensorManager_AttemptRecovery(&g_sensors) == OSBAMS_STATUS_OK);
    SensorManager_ReadAll(&g_sensors, &reading);
    assert(SensorManager_GetHealth(&g_sensors, SENSOR_CH_CURRENT) == SENSOR_HEALTH_ONLINE);
    return SensorManager_GetHealth(&g_sensors, SENSOR_CH_BUS_VOLTAGE) == SENSOR_HEALTH_NOT_FITTED
        && (reading.fault_mask & (1U << SENSOR_CH_BUS_VOLTAGE));
}

static void check_diagnostics_and_sub_milliamp_sign(void)
{
    sensor_reading_t reading;
    sensor_manager_t sensors;
    assert(SensorManager_Init(&sensors) == OSBAMS_STATUS_OK);

    phase = MATHOF;
    assert(SensorManager_ReadAll(&sensors, &reading) == OSBAMS_STATUS_SENSOR_FAILURE);
    assert(!(reading.fault_mask & (1U << SENSOR_CH_BUS_VOLTAGE)));
    assert(reading.bus_voltage_mv == 40000);
    assert(reading.fault_mask & (1U << SENSOR_CH_CURRENT));
    assert(reading.fault_mask & (1U << SENSOR_CH_POWER));
    assert(!reading.all_valid);

    phase = TRIM_INVALID;
    assert(SensorManager_ReadAll(&sensors, &reading) == OSBAMS_STATUS_SENSOR_FAILURE);
    assert(reading.fault_mask & (1U << SENSOR_CH_BUS_VOLTAGE));
    assert(reading.fault_mask & (1U << SENSOR_CH_CURRENT));
    assert(reading.fault_mask & (1U << SENSOR_CH_POWER));
    assert(!reading.all_valid);

    phase = SUB_MILLIAMP;
    assert(SensorManager_ReadAll(&sensors, &reading) == OSBAMS_STATUS_OK);
    assert(reading.current_ma == 0);
    assert(reading.power_mw < 0);

    /* -0.38146 mA at gain 4 with +1 mA offset is still negative. */
    assert(SensorManager_SetCalibration(&sensors, SENSOR_CH_CURRENT, 1, 4000000)
           == OSBAMS_STATUS_OK);
    assert(SensorManager_ReadAll(&sensors, &reading) == OSBAMS_STATUS_OK);
    assert(reading.current_ma == 0);
    assert(!(reading.fault_mask & (1U << SENSOR_CH_POWER)) && reading.power_mw == -15);
}

static void reset_loop_fixture(void)
{
    phase = 0;
    now_ms = 0;
    next_tick_ms = 500;
    near_tick_reads = 0;
    off_current_fault_at_tick = ack_rejected = identified_flag_map = false;
    idle_during_recovery = estop_during_recovery = false;
    ack_conversion_read = false;
    GPIOA->IDR = 0;
    GPIOC->IDR = 1U << 9;
    memset(frames, 0, sizeof(frames));
}

static void check_near_deadline_ack(bool healthy)
{
    near_deadline = true;
    healthy_tick = healthy;
    GPIOC->IDR = 1U << 9;
    if (setjmp(frames_complete) == 0) Firmware_Main();
    assert(near_tick_reads == 1 && frames[EARLY_ACK][0] == '\0');
    if (healthy)
        assert(!g_safety.fault_latched);
    else
        assert(off_current_fault_at_tick);
    const char *expected = healthy ? "OSBAMS,1,2,1000,40000,-50,-2000,250,0,IDLE,E6F3\r\n" :
                                     "OSBAMS,1,2,1000,40000,1249,2000,250,64,FAULT,FC5E\r\n";
    assert(strcmp(frames[OFF_CURRENT_AFTER_ACK], expected) == 0);

    near_deadline = false;
    healthy_tick = false;
    reset_loop_fixture();
}

static bool check_retrip_during_ack(bool evaluation_faults)
{
    recovery_case = evaluation_faults ? RETRIP_FAULT : RETRIP_HEALTHY;
    if (setjmp(frames_complete) == 0) Firmware_Main();
    bool passed = !idle_during_recovery && estop_during_recovery &&
        TestController_GetState() == TEST_ESTOP && strstr(frames[EARLY_ACK], ",E_STOP,") &&
        g_safety.fault_latched &&
        g_safety.fault_timestamp_us == (evaluation_faults ? 600000U : 500000U);
    recovery_case = NORMAL;
    reset_loop_fixture();
    return passed;
}

static bool check_overlong_ack(void)
{
    recovery_case = OVERLONG_ACK;
    if (setjmp(frames_complete) == 0) Firmware_Main();
    bool passed = !idle_during_recovery && frames[EARLY_ACK][0] == '\0' &&
        strstr(frames[OFF_CURRENT_AFTER_ACK], ",E_STOP,") && strstr(frames[ACK], ",IDLE,");
    recovery_case = NORMAL;
    reset_loop_fixture();
    return passed;
}

int main(int argc, char **argv)
{
    check_frame_bounds();
    check_near_deadline_ack(true);
    check_near_deadline_ack(false);
    unsigned failures = 0;
    if (!check_retrip_during_ack(false)) {
        fputs("FAIL E-stop re-trip during healthy ACK evaluation must block IDLE\n", stderr);
        failures++;
    }
    if (!check_retrip_during_ack(true)) {
        fputs("FAIL E-stop re-trip must take priority over a fresh evaluation fault\n", stderr);
        failures++;
    }
    if (!check_overlong_ack()) {
        fputs("FAIL overlong UART line must discard trailing ACK and accept the next standalone ACK\n", stderr);
        failures++;
    }
    if (setjmp(frames_complete) == 0) Firmware_Main();
    assert(phase == FRAME_COUNT);
    assert(ack_rejected);
    assert(Load_DisableCount() >= 3U); /* self-check, E-stop, sensor fault */

    /* Golden CRCs generated with the existing Python v1 implementation. */
    static const struct { const char *name; const char *frame; } expected[FRAME_COUNT] = {
        [ESTOP] = { "actual E-stop state", "OSBAMS,1,1,500,40000,-50,-2000,250,0,E_STOP,3C06\r\n" },
        [EARLY_ACK] = { "healthy ACK between ticks", "OSBAMS,1,2,600,40000,-50,-2000,250,0,IDLE,9AD4\r\n" },
        [OFF_CURRENT_AFTER_ACK] = { "next tick detects off-current", "OSBAMS,1,3,1000,40000,1249,2000,250,64,FAULT,9B6B\r\n" },
        [ACK] = { "ACK uses one conversion and preserves its timestamp", "OSBAMS,1,4,1500,40000,-50,-2000,250,0,IDLE,D73B\r\n" },
        [STALE] = { "stale current is flagged as electrical failure", "OSBAMS,1,5,2000,40000,-50,-2000,250,1,FAULT,7D7C\r\n" },
        [TEMP_NOT_READY] = { "unready TC74 is flagged as temperature failure", "OSBAMS,1,6,2500,40000,-50,-2000,250,2,FAULT,877F\r\n" },
        [FEEDBACK_AND_ADC_FAIL] = { "PC9 feedback and ADC errors use separate v1 bits", "OSBAMS,1,7,3000,40000,-50,-2000,250,65,FAULT,69E2\r\n" },
        [CURRENT_IO_FAIL] = { "failed current does not masquerade as temperature failure", "OSBAMS,1,8,3500,40000,-50,-2000,250,1,FAULT,DFAA\r\n" },
        [POWER_IO_FAIL] = { "failed power is marked unavailable", "OSBAMS,1,9,4000,40000,-50,-2000,250,1,FAULT,4BB3\r\n" },
        [OVERTEMP] = { "safety evaluation reports overtemperature", "OSBAMS,1,10,4500,40000,-50,-2000,600,4,FAULT,1F14\r\n" },
        [ACK_HIGH] = { "ACK_HIGH", "OSBAMS,1,11,5000,40000,1249,2000,250,64,FAULT,71A7\r\n" },
        [ACK_CLEAR] = { "ACK_CLEAR", "OSBAMS,1,12,5500,40000,-50,-2000,250,0,IDLE,8779\r\n" },
        [HIGH_CURRENT] = { "HIGH_CURRENT", "OSBAMS,1,13,6000,40000,1249,2000,250,64,FAULT,3988\r\n" },
        [CURRENT_LOST] = { "CURRENT_LOST", "OSBAMS,1,14,6500,40000,1249,2000,250,1,FAULT,1353\r\n" },
        [MATHOF] = { "MATHOF", "OSBAMS,1,15,7000,40000,1249,2000,250,1,FAULT,40FF\r\n" },
        [TRIM_INVALID] = { "TRIM_INVALID", "OSBAMS,1,16,7500,40000,1249,2000,250,1,FAULT,627E\r\n" },
        [SUB_MILLIAMP] = { "SUB_MILLIAMP", "OSBAMS,1,17,8000,40000,0,-15,250,0,FAULT,ECAD\r\n" },
        [SUB_POSITIVE] = { "SUB_POSITIVE", "OSBAMS,1,18,8500,40000,0,15,250,0,FAULT,158F\r\n" },
        [TEMP_NOT_FITTED] = { "TEMP_NOT_FITTED", "OSBAMS,1,19,9000,40000,-50,-2000,250,2,FAULT,404D\r\n" },
    };

    if (!off_current_fault_at_tick) {
        fputs("FAIL missing LOAD_OFF_CURRENT fault at the 1000 ms tick after the 600 ms ACK\n", stderr);
        failures++;
    }
    for (unsigned i = 0; i < FRAME_COUNT; ++i) {
        if (argc > 1 && strcmp(argv[1], "frames") == 0) fputs(frames[i], stdout);
        if (strcmp(frames[i], expected[i].frame) == 0) continue;
        fprintf(stderr, "FAIL %s\n  expected: %s  actual:   %s",
                expected[i].name, expected[i].frame, frames[i]);
        failures++;
    }
    if (!check_recovery_preserves_unfitted_channel()) {
        fputs("FAIL recovering INA228 revives explicitly unfitted voltage\n", stderr);
        failures++;
    }
    if (!identified_flag_map || idle_on_bad_ack) {
        fprintf(stderr, "FAIL BOOT map identified=%d, IDLE during high-current ACK=%d\n",
                identified_flag_map, idle_on_bad_ack);
        failures++;
    }
    check_diagnostics_and_sub_milliamp_sign();
    if (failures == 0 && argc == 1) puts("Live firmware telemetry checks passed.");
    return failures != 0;
}
