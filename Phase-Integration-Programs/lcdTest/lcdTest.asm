!cpu w65c02

; VIA registers
PORTB = $6000
PORTA = $6001
DDRB  = $6002
DDRA  = $6003

; LCD control signals on port A
E  = $80              ; PA7 -> LCD Enable
RW = $40              ; PA6 -> LCD Read/Write
RS = $20              ; PA5 -> LCD Register Select

* = $8000

viaInit:
    SEI
    CLD

    ; Initialize stack pointer.
    ; Requires working RAM at $0100-$01FF.
    LDX #$FF
    TXS

    ; Start with data and control output latches low.
    STZ PORTA
    STZ PORTB

    ; PB0-PB7 are outputs connected to LCD DB0-DB7.
    LDA #$FF
    STA DDRB

    ; PA5-PA7 are outputs.
    LDA #$E0
    STA DDRA

    ; Wait at least approximately 50 ms at <= 1 MHz.
    LDX #10

powerWait:
    JSR delay
    DEX
    BNE powerWait

lcdInit:
    ; Initialize the 8-bit interface.
    ; Each call includes a delay.
    LDA #$30
    JSR lcdInstruction

    LDA #$30
    JSR lcdInstruction

    LDA #$30
    JSR lcdInstruction

    ; 8-bit interface, two lines, 5x8 font.
    LDA #$38
    JSR lcdInstruction

    ; Display off while configuring.
    LDA #$08
    JSR lcdInstruction

    ; Clear display and reset cursor position.
    LDA #$01
    JSR lcdInstruction

    ; Increment cursor after writes; do not scroll.
    LDA #$06
    JSR lcdInstruction

    ; Display on, cursor on, blink on.
    LDA #$0F
    JSR lcdInstruction

    ; Print one character at the first position.
    LDA #"F"
    JSR lcdCharacter

done:
    JMP done

; --------------------------------------------------
; Send an LCD command.
; Input: A = command
; Clobbers A; preserves X and Y.
; --------------------------------------------------
lcdInstruction:
    STA PORTB
    LDA #0            ; RS=0, RW=0, E=0
    JMP lcdWrite

; --------------------------------------------------
; Send a character.
; Input: A = character code
; Clobbers A; preserves X and Y.
; --------------------------------------------------
lcdCharacter:
    STA PORTB
    LDA #RS           ; RS=1, RW=0, E=0

; Shared write sequence.
lcdWrite:
    STA PORTA         ; Establish control signals, E low

    ORA #E
    STA PORTA         ; E high

    AND #$7F
    STA PORTA         ; E low: complete the write

    JSR delay         ; Wait for LCD to finish
    RTS

; --------------------------------------------------
; Approximately 5.1 ms at 1 MHz; longer below 1 MHz.
; Long enough for ordinary commands and clear/home.
; Preserves X and Y.
; --------------------------------------------------
delay:
    PHX
    PHY
    LDY #4

delayOuter:
    LDX #$FF

delayInner:
    DEX
    BNE delayInner

    DEY
    BNE delayOuter

    PLY
    PLX
    RTS

; Trap unexpected NMI or IRQ/BRK.
lcdFault:
    JMP lcdFault

; Pad ROM and install vectors.
!fill $FFFA - *, $EA
!word lcdFault        ; $FFFA: NMI
!word viaInit         ; $FFFC: RESET
!word lcdFault        ; $FFFE: IRQ/BRK
