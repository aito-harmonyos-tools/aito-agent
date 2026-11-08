/* Minimal entry for this constructor-free executable, ARM Linux EABI.
 * ABI reference: glibc 2.22 sysdeps/arm/start.S (see README).
 */
.syntax unified
.arm
.text
.global _start
.type _start,%function
_start:
    mov fp, #0
    mov lr, #0
    pop {r1}
    mov r2, sp
    push {r2}
    push {r0}
    ldr r3, =empty_init
    push {r3}
    ldr r0, =main
    bl __libc_start_main
    b .
empty_init:
    bx lr
.section .note.GNU-stack,"",%progbits
