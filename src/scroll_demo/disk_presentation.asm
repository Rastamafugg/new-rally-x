; Native 256 x 224 bitmap, 32 x 28 eight-pixel cells. Code and records
; remain in PAR6 while PAR2..PAR5 address the four bitmap pages.
        pragma nodollarlocal,6809
        setdp $00
        include "disk_layout.inc"
        include "disk_audio_layout.inc"
        include "disk_presentation_layout.inc"
        include "presentation-imports.inc"
        org $d000
        jmp pres_cold
        jmp pres_warm
pres_cold
        ldx #pres_theme
pres_zero
        clr ,x+
        cmpx #$1600
        blo pres_zero
        inc pres_bonus
        lda #aud_off           ; payload state has never owned a sound device
        sta aud_active
        bra pres_title
pres_warm
        lda #$ff
        jsr disk_audio_post
        jsr disk_audio_service
        tst pres_attract
        lbne pres_title
        clr pres_new
        ; Insert the final score into the sorted five-entry session table.
        ldx #score
        ldy #pres_final
pres_copy_final
        lda ,x+
        sta ,y+
        cmpx #score+6
        blo pres_copy_final
        ldu #pres_scores
pres_rank
        ldx #pres_final
        tfr u,y
        ldb #6
pres_compare
        lda ,x+
        cmpa ,y+
        bhi pres_insert
        blo pres_next_rank
        decb
        bne pres_compare
pres_next_rank
        leau 6,u
        cmpu #pres_scores+30
        blo pres_rank
        bra pres_over
pres_insert
        cmpu #pres_scores
        bne pres_shift_setup
        inc pres_new
        lda #AUD_RECORD
        jsr disk_audio_post
pres_shift_setup
        ldx #pres_scores+29
pres_shift
        cmpx #pres_scores+5
        bls pres_store
        leay -6,x
        pshs u
        cmpy ,s++
        blo pres_store
        lda ,y
        sta ,x
        leax -1,x
        bra pres_shift
pres_store
        ldx #pres_final
        ldb #6
pres_store_digit
        lda ,x+
        sta ,u+
        decb
        bne pres_store_digit
pres_over
        lda #5
        bra pres_enter
pres_title
        clra
pres_enter
        sta pres_screen
        clr pres_select
        clr pres_idle
        clr pres_idle+1
        lda #1
        sta pres_lock
        jsr keyboard_init
        lda #$34
        sta $ff01
        sta $ff03
        sta $ff21
        sta $ff23
        lda $ff00
        lda $ff20
        jsr disk_audio_switch
        lda #0
        sta $ffa2
        lda #1
        sta $ffa3
        lda #2
        sta $ffa4
        lda #3
        sta $ffa5
        ldx #$4000
        ldd #0
pres_clear
        std ,x++
        cmpx #$c000
        blo pres_clear
        std $ff9d
        ldd #$807a              ; 256 pixels, 225 scanlines; last line blank
        std $ff98
        clr $ff9f
        ldx #pres_palette
        ldy #$ffb0
pres_palette_copy
        lda ,x+
        sta ,y+
        cmpy #$ffc0
        blo pres_palette_copy
        lda #pres_white
        sta pres_ink
        lda pres_screen
        lsla
        ldx #pres_screens
        ldx a,x
        ldy ,x++
        lda ,x+
        sta pres_count
        stx pres_rows
        ldx #$4c10              ; row 3, column 4
        jsr pres_text
        ldy #pres_help
        ldx #$a408              ; row 25, column 2
        jsr pres_text
        tst pres_new
        beq pres_paint_all
        lda pres_screen
        cmpa #5
        bne pres_paint_all
        ldy #pres_record_text
        ldx #$5810
        jsr pres_text
pres_paint_all
        clr pres_paint
pres_paint_next
        jsr pres_row
        inc pres_paint
        lda pres_paint
        cmpa pres_count
        blo pres_paint_next
        lda #8
        sta $ff92
        lda #1
        sta pres_mode
        andcc #$af
pres_loop
        jsr wait_fresh_blank
        lda aud_source
        jsr disk_audio_service
        cmpa aud_source
        beq pres_read_input
        lda pres_screen
        cmpa #2
        beq pres_paint_all     ; an asynchronous SSC failure selected Off
pres_read_input
        jsr pres_read
        sta pres_input
        bita #16
        beq pres_not_fire
        lda pres_fire
        cmpa #30
        bhs pres_repeat_input
        inc pres_fire
        lda pres_fire
        cmpa #30
        bne pres_repeat_input
        lda #32
        sta pres_input
        bra pres_dispatch
pres_not_fire
        clr pres_fire
pres_repeat_input
        lda pres_input
        beq pres_released
        tst pres_lock
        bne pres_loop
        cmpa pres_held
        bne pres_initial
        dec pres_repeat
        bne pres_loop
        lda #7
        sta pres_repeat
        lda pres_input
        bita #$30              ; select/back never repeat
        bne pres_loop
        bra pres_dispatch
pres_initial
        sta pres_held
        lda #20
        sta pres_repeat
        bra pres_dispatch
pres_released
        clr pres_lock
        clr pres_held
        ; Title idle timeout invokes the same fully rebuilt gameplay path.
        ldd pres_idle
        addd #1
        std pres_idle
        lda pres_screen
        cmpa #5
        bne pres_idle_title
        ldd pres_idle
        cmpd #300
        lbhs pres_title
pres_idle_title
        ldd pres_idle
        cmpd #1800
        lblo pres_loop
        tst pres_screen
        lbne pres_loop
        lda #1
        bra pres_play
pres_dispatch
        clr pres_idle
        clr pres_idle+1
        lda pres_input
        bita #32
        lbne pres_back
        bita #3
        beq pres_activate
        lda pres_select
        sta pres_paint
        lda pres_input
        bita #1
        beq pres_down
        dec pres_select
        bpl pres_moved
        lda pres_count
        deca
        sta pres_select
        bra pres_moved
pres_down
        inc pres_select
        lda pres_select
        cmpa pres_count
        blo pres_moved
        clr pres_select
pres_moved
        jsr pres_row
        lda pres_select
        sta pres_paint
        jsr pres_row
        lbra pres_loop
pres_activate
        jsr pres_descriptor
        lda 7,u
        cmpa #7
        lbeq pres_back
        cmpa #11
        lbeq pres_title
        cmpa #3
        blo pres_start
        cmpa #6
        bhi pres_setting
        suba #3
        ldx #pres_action_screens
        lda a,x
pres_screen_action
        lbra pres_enter
pres_start
        tsta
        beq pres_setting
        deca
pres_play
        sta pres_attract
        lda #$ff
        jsr disk_audio_post
        jsr disk_audio_service
        orcc #$50
        clr $ff92
        clr pres_mode
        ldx #$ffb0
pres_leave_black
        clr ,x+
        cmpx #$ffc0
        blo pres_leave_black
        ; Neither terrain owner may inherit menu pixels or an earlier game.
        ; Clear all 48 terrain pages before native occupancy/owner cold fills.
        clra
pres_terrain_page
        sta $ffa2
        pshs a
        ldx #$4000
        ldd #0
pres_terrain_word
        std ,x++
        cmpx #$6000
        blo pres_terrain_word
        puls a
        inca
        cmpa #$30
        blo pres_terrain_page
        rts
pres_setting
        ldx 2,u
        lbeq pres_loop
        lda pres_screen
        cmpa #2
        bne pres_cycle
        lda 7,u
        cmpa #8
        beq pres_source
        lda aud_source
        cmpa #aud_off
        lbeq pres_loop
        lda pres_select
        cmpa #1
        bne pres_cycle
        lda aud_source
        cmpa #2
        beq pres_cycle
        cmpa #3
        lbne pres_loop
pres_cycle
        lda ,x
        inca
        cmpa 6,u
        blo pres_save_setting
        clra
pres_save_setting
        sta ,x
        lda pres_screen
        cmpa #2
        bne pres_setting_draw
        jsr disk_audio_switch
        bra pres_preview
pres_source
        jsr disk_audio_next_source
pres_preview
        lda aud_source
        cmpa #aud_off
        beq pres_setting_draw
        lda #AUD_FLAG
        clrb
        jsr disk_audio_post
pres_setting_draw
        lda pres_select
        sta pres_paint
        lda pres_screen
        cmpa #2
        lbeq pres_paint_all     ; source changes enable/disable dependent rows
        jsr pres_row
        lda pres_screen
        cmpa #1
        bne pres_setting_done
        lda pres_select
        cmpa #1
        bne pres_setting_done
        lda #2
        sta pres_paint
        jsr pres_row
pres_setting_done
        lbra pres_loop
pres_back
        lda pres_screen
        cmpa #2
        beq pres_to_options
        lbra pres_title
pres_to_options
        lda #1
        lbra pres_enter

; U = selected record. pres_row uses pres_paint instead of pres_select.
pres_descriptor
        lda pres_select
        bra pres_record
pres_row_record
        lda pres_paint
pres_record
        ldb #8
        mul
        ldu pres_rows
        leau d,u
        rts
; Paint one eight-scanline row, including all old value/background pixels.
pres_row
        jsr pres_row_record
        lda pres_paint
        lsla
        adda #8
        lsla
        lsla                   ; cell row * 1024
        adda #$40
        clrb
        tfr d,x
        pshs x,u
        ldy #512
        ldd #0
pres_erase_row
        std ,x++
        leay -1,y
        bne pres_erase_row
        puls x,u
        leax 8,x
        lda #pres_white
        ldb pres_paint
        cmpb pres_select
        bne pres_row_colour
        lda #pres_yellow
pres_row_colour
        sta pres_ink
        pshs x,u
        ldy ,u
        lda pres_screen
        cmpa #3
        bne pres_binding_ready
        tst pres_control
        beq pres_binding_ready
        ldb pres_paint
        cmpb #5
        bhs pres_binding_ready
        ldy #pres_joy_controls
        lslb
        clra
        ldy d,y
pres_binding_ready
        jsr pres_text
        puls x,u
        leax 60,x              ; value starts at column 17
        lda 7,u
        cmpa #10
        beq pres_score_row
        cmpa #11
        beq pres_final_row
        ldy 2,u
        lbeq pres_draw_done
        lda pres_screen
        cmpa #2
        bne pres_value
        lda aud_source
        cmpa #aud_off
        bne pres_active_value
        lda pres_paint
        beq pres_value
        ldy #pres_disabled
        bra pres_value_text
pres_active_value
        lda pres_paint
        cmpa #1
        bne pres_value
        lda aud_source
        cmpa #1
        bne pres_chip_value
        ldy #pres_onebit
        bra pres_value_text
pres_chip_value
        cmpa #2
        beq pres_value
        cmpa #3
        beq pres_value
        ldy #pres_native
        bra pres_value_text
pres_value
        lda pres_screen
        cmpa #1
        bne pres_regular_value
        lda pres_paint
        cmpa #2
        bne pres_regular_value
        tst pres_lives
        beq pres_regular_value
        ldb pres_bonus
        ldy #pres_bonus_four
        bra pres_value_index
pres_regular_value
        ldb ,y
        ldy 4,u
pres_value_index
        clra
        lslb
        ldy d,y
pres_value_text
        jmp pres_text
pres_score_row
        lda pres_paint
        ldb #6
        mul
        ldy #pres_scores
        leay d,y
        bra pres_digits
pres_final_row
        ldy #pres_final
pres_digits
        ldb #6
pres_digit
        lda ,y+
        adda #2                ; glyph 2 = zero
        pshs b,y
        jsr pres_char
        puls b,y
        decb
        bne pres_digit
pres_draw_done
        rts

pres_text
        lda ,y+
        beq pres_draw_done
        pshs y
        bsr pres_char
        puls y
        bra pres_text
pres_char
        pshs x,u
        deca
        ldb #8
        mul
        ldu #pres_font
        leau d,u
        lda #8
        sta pres_scan
pres_glyph_line
        lda ,u+
        sta pres_bits
        ldb #4
pres_glyph_pair
        clra
        asl pres_bits
        bcc pres_pixel_two
        lda pres_ink
        lsla
        lsla
        lsla
        lsla
pres_pixel_two
        asl pres_bits
        bcc pres_pixel_store
        ora pres_ink
pres_pixel_store
        sta ,x+
        decb
        bne pres_glyph_pair
        leax 124,x
        dec pres_scan
        bne pres_glyph_line
        puls x,u
        leax 4,x
        rts

; Keyboard plus right joystick. Bits: up/down/left/right/select/back.
pres_read
        lda #$ff
        sta $ff02
        lda $ff00
        coma
        anda #5
        sta pres_buttons       ; buttons share keyboard rows: mask ghosts
        ldu #pres_key_table
        clrb
pres_key
        lda ,u+
        sta $ff02
        lda $ff00
        ora pres_buttons
        anda ,u+
        bne pres_key_skip
        orb ,u
pres_key_skip
        leau 1,u
        cmpu #pres_key_end
        blo pres_key
        pshs b
        lda #$ff
        sta $ff02
        lda pres_buttons
        tsta
        beq pres_no_button
        lda #16
        ora ,s
        sta ,s
pres_no_button
        clra
        ldb #80
        jsr disk_audio_compare_joystick
        tsta
        bne pres_x_high
        lda #4
        bra pres_joy_bit
pres_x_high
        clra
        ldb #176
        jsr disk_audio_compare_joystick
        tsta
        beq pres_y
        lda #8
pres_joy_bit
        ora ,s
        sta ,s
pres_y
        lda #1
        ldb #80
        jsr disk_audio_compare_joystick
        tsta
        bne pres_y_high
        lda #1
        bra pres_joy_y_bit
pres_y_high
        lda #1
        ldb #176
        jsr disk_audio_compare_joystick
        tsta
        beq pres_read_done
        lda #2
pres_joy_y_bit
        ora ,s
        sta ,s
pres_read_done
        puls a,pc

pres_white equ 1
pres_yellow equ 2
pres_palette
        fcb 0,63,54,18,36,9,27,45,0,0,0,0,0,0,0,0
pres_key_table
        fcb $f7,8,1,$ef,8,2,$df,8,4,$bf,8,8
        fcb $7f,4,1,$f7,4,2,$fd,1,4,$ef,1,8
        fcb $fe,64,16,$7f,8,16,$fb,64,32
pres_key_end
pres_action_screens
        fcb 1,3,4,2
pres_code_end
pres_font
        includebin "presentation-font.bin"
pres_font_end
        include "presentation-data.inc"
pres_end
        ifgt pres_end-$dc00
        error "Presentation overlaps XOR theme patches"
        endc
