;   AI usage declaration (chatgpt 6.1 sol, high): Modification of via test program and clarification of TXS
;
;   TODO:
;     - Assign port outputs for ram retrieval indicator
;     - Store test pattern in memory
;     - Load pattern in new register
;     - Compare register to stored value
;     - Output result to via

!cpu w65c02

;const
PORTB = $6000
DDRB  = $6002

* = $8000

ramInit:
    SEI                 ;   set maskable interrupts as disabled

    LDX #$FF
    TXS                 ;   initialize stack pointer to $FF
    STX DDRB            ;   configure Port B as outputs

    LDX #$00            ;   clear x register

ramLoop:
    LDX #$06            ;   execution reaches here after RTS
    STX PORTB           ;   display 6 after returning successfully

    JSR ramSubroutine   ;   save return information in stack RAM
    JMP ramLoop        ;   loop back to 6

ramSubroutine:
    LDX #$07
    STX PORTB           ;   display 7 inside the subroutine
    RTS                 ;   recover return information from RAM

ramFault:
    JMP ramFault

!fill $fffa - *, $ea    ;   pad w/ NOPs
!word ramFault          ;   NMI vector
!word ramInit           ;   reset vector
!word ramFault          ;   IRQ/BRK vector