;   to do:
;   - v1: print out a singular character on LCD screen
;   - v2: print out entire string of characters on screen

!cpu w65c02

;   const
PORTB = $6000   ;   via output port for display
PORTA = $6001   ;   via output port for display enable
DDRB = $6002    ;   config via output port b
DDRA = $6003    ;   config via output port a

E = $80     ;   display enable
RW = $40    ;   read/write enable
RS = $20    ;   register select
* = $8000

viaInit:
    SEI         ;   set maskable interrupts as disabled

    ;   config all eight pins as outputs, init stack pointer 
    LDX #$FF
    TXS
    STX DDRB
    
    ;   config pins 5-7 (designated to RS, RW, E) as outputs
    LDX #$E0
    STX DDRA

    LDX #$00    ;   clear x register, initializes counter
    JMP lcdInit

lcdInit:
    ;   Set top 3 pins on port A to output
    LDA #$E0
    STA PORTA
    
    ;   Set 8-bit mode, 2 ln disp, 5x10 font
    LDA #%00111100  
    STA PORTB
    JSR lcdInstruction  ;   also counts as a ram test I guess
    
    ;   set display on, cursor on, blink on
    LDA #%00001111  
    STA PORTB
    JSR lcdInstruction  ;   

    ;   inc and shift cursor, don't scroll text
    LDA #%00000110      
    STA PORTB
    JSR lcdInstruction  ;

    LDA #"F"
    STA PORTB

    LDA #RS  ;   clr rs/rw/e bits
    STA PORTA
    LDA #(RS | E)  ;   set enable pin to send instruction
    STA PORTA
    LDA #RS  ;   clr rs/rw/e bits
    STA PORTA
    

lcdInstruction:
    LDA #0  ;   clr rs/rw/e bits
    STA PORTA
    LDA #E  ;   set enable pin to send instruction
    STA PORTA
    LDA #0  ;   clr rs/rw/e bits
    STA PORTA
    RTS     ;   jump back from subroutine

lcdFault:
    JMP lcdFault    ;   trap unexpected interrupts

;   Pad the ROM and place the interrupt/reset vectors.
!fill $fffa - *, $ea    ;   pad w/ NOPs
!word lcdFault          ;   NMI vector
!word lcdInit           ;   reset vector
!word lcdFault          ;   IRQ/BRK vector