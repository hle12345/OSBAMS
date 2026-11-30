#ifndef HOST_TEST_STM32L476XX_H
#define HOST_TEST_STM32L476XX_H

#include <stdint.h>

/* Registers used by the application-loop host fixture. */
typedef struct {
    uint32_t MODER, ODR, IDR, BSRR, OTYPER, PUPDR;
} GPIO_TypeDef;

typedef struct {
    uint32_t AHB2ENR, APB1ENR1;
} RCC_TypeDef;

typedef struct {
    uint32_t CR1, PSC, ARR, CNT, EGR, SR, DIER;
} TIM_TypeDef;

extern TIM_TypeDef host_tim6;
#define TIM6 (&host_tim6)
#define RCC_APB1ENR1_TIM6EN (1U << 4)
#define TIM_EGR_UG 1U
#define TIM_SR_UIF 1U
#define TIM_DIER_UIE 1U
#define TIM_CR1_CEN 1U
#define TIM6_DAC_IRQn 54
static inline void NVIC_SetPriority(int irq, unsigned priority) { (void)irq; (void)priority; }
static inline void NVIC_EnableIRQ(int irq) { (void)irq; }
static inline void __disable_irq(void) {}
static inline void __enable_irq(void) {}

extern GPIO_TypeDef host_gpioa, host_gpioc;
extern RCC_TypeDef host_rcc;

#define GPIOA (&host_gpioa)
#define GPIOC (&host_gpioc)
#define RCC (&host_rcc)
#define RCC_AHB2ENR_GPIOAEN (1U << 0)
#define RCC_AHB2ENR_GPIOCEN (1U << 2)
#define GPIO_MODER_MODE5 (3U << 10)
#define GPIO_MODER_MODE5_0 (1U << 10)

uint32_t SysTick_Config(uint32_t ticks);

#endif
