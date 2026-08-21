cmake_minimum_required(VERSION 3.20)
project(bhavana_firmware C)

set(CMAKE_C_STANDARD 99)
set(CMAKE_C_STANDARD_REQUIRED ON)

# Source files
set(SOURCES
    src/main.c
    src/uart_driver.c
    src/command_parser.c
    src/gpio_controller.c
    src/crc16.c
)

# Header include directories
include_directories(src)

# Option to build for ARM Cortex-M3 (STM32F103) or Native Host (for simulation/testing)
option(STM32_CROSS_COMPILE "Build with arm-none-eabi toolchain" OFF)

if(STM32_CROSS_COMPILE)
    set(CMAKE_SYSTEM_NAME Generic)
    set(CMAKE_SYSTEM_PROCESSOR arm)
    set(CMAKE_C_COMPILER arm-none-eabi-gcc)
    set(CMAKE_OBJCOPY arm-none-eabi-objcopy)
    set(CMAKE_SIZE arm-none-eabi-size)

    # MCU flags
    set(MCU_FLAGS "-mcpu=cortex-m3 -mthumb -mfloat-abi=soft")
    set(CMAKE_C_FLAGS "${CMAKE_C_FLAGS} ${MCU_FLAGS} -Wall -Wextra -O2 -g")

    add_executable(${PROJECT_NAME}.elf ${SOURCES})

    # Generate .hex and .bin
    add_custom_command(TARGET ${PROJECT_NAME}.elf POST_BUILD
        COMMAND ${CMAKE_OBJCOPY} -O ihex ${PROJECT_NAME}.elf ${PROJECT_NAME}.hex
        COMMAND ${CMAKE_OBJCOPY} -O binary ${PROJECT_NAME}.elf ${PROJECT_NAME}.bin
        COMMAND ${CMAKE_SIZE} ${PROJECT_NAME}.elf
    )
else()
    # Native build for code syntax verification & unit testing
    add_library(firmware_core STATIC
        src/uart_driver.c
        src/command_parser.c
        src/gpio_controller.c
        src/crc16.c
    )
    
    add_executable(firmware_app src/main.c)
    target_link_libraries(firmware_app PRIVATE firmware_core)
endif()
