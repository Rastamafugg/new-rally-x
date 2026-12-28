; PAR5 is restored before returning to the renderer. IRQ and FIRQ are fixed.
disk_audio_service
        pshs cc,d,x,y,u,dp
        ldx #$a000
        bra disk_audio_map
disk_audio_switch
        pshs cc,d,x,y,u,dp
        ldx #$a003
disk_audio_map
        lda $ffa5
        pshs a
        lda #DISK_AUDIO
        sta $ffa5
        jsr ,x
        puls a
        sta $ffa5
        puls cc,d,x,y,u,dp,pc

; A=cue ID, B=parameter, FE=stop cue B, FF=stop all. A cue's latest
; command wins until service. A stop-all supersedes all older commands.
disk_audio_post
        pshs cc,d,x
        ldx #aud_command
        cmpa #16
        blo disk_audio_post_start
        cmpa #$fe
        beq disk_audio_post_stop
        cmpa #$ff
        bne disk_audio_post_done
disk_audio_clear_commands
        clr ,x++
        cmpx #aud_stop_all
        blo disk_audio_clear_commands
        lda #1
        sta aud_stop_all
        bra disk_audio_post_done
disk_audio_post_stop
        cmpb #16
        bhs disk_audio_post_done
        lslb
        abx
        lda #2
        bra disk_audio_post_command
disk_audio_post_start
        lsla
        leax a,x
        stb 1,x
        lda #1
disk_audio_post_command
        sta ,x
disk_audio_post_done
        puls cc,d,x,pc

; Cycle the settings source in Ladybug ID order, skipping absent devices.
; Invoke switch after changing source or waveform. Octave and mix are live.
disk_audio_next_source
        pshs cc,d
        lda aud_source
disk_audio_next_try
        inca
        cmpa #7
        blo disk_audio_next_bit
        clra
disk_audio_next_bit
        bsr disk_audio_source_bit
        bitb aud_mask
        beq disk_audio_next_try
        sta aud_source
        bsr disk_audio_switch
        puls cc,d,pc

; A = valid source, B = corresponding availability bit.
disk_audio_source_bit
        pshs x
        leax disk_audio_source_bits,pcr
        ldb a,x
        puls x,pc
disk_audio_source_bits
        fcb 1,2,4,8,16,32,64
; C and V issue coin and service events on key-down in the disk build.
; C is row 0, column 3; V is row 2, column 6.
disk_audio_credits
        ldb #$f7
        stb $ff02
        lda $ff00
        coma
        anda #1
        lsla
        lsla
        ldb #$bf
        stb $ff02
        ldb $ff00
        comb
        andb #4
        lsrb
        pshs b
        ora ,s+
        ldb aud_credit_keys
        sta aud_credit_keys
        pshs b
        eora ,s+
        anda aud_credit_keys
        bita #4
        beq disk_audio_service_key
        AUD_CUE AUD_COIN
disk_audio_service_key
        bita #2
        beq disk_audio_credits_done
        AUD_CUE AUD_SERVICE
disk_audio_credits_done
        rts

; A = selector (0..3), B = DAC threshold (top six bits).
; Return A = comparator bit ($80 or 0). Preserve the sound route, DAC
; output and PB1 data. Hold FIRQ off only for the comparator transaction.
disk_audio_compare_joystick
        pshs cc,d
        orcc #$50
        lda $ff23
        pshs a
        anda #$f7
        sta $ff23
        ldb $ff20
        pshs b
        lda $ff01
        ldb $ff03
        pshs d
        ldb #$34
        lda 5,s                 ; selector
        bita #1
        beq disk_joy_axis_a
        orb #8
disk_joy_axis_a
        stb $ff01
        ldb #$34
        bita #2
        beq disk_joy_axis_b
        orb #8
disk_joy_axis_b
        stb $ff03
        lda 6,s                 ; threshold
        anda #$fc
        ldb 2,s                 ; retain non-DAC port bits
        andb #3
        pshs b
        ora ,s+
        sta $ff20
        nop
        nop
        lda $ff00
        anda #$80
        ldb ,s+
        stb $ff01
        ldb ,s+
        stb $ff03
        ldb ,s+
        stb $ff20
        ldb ,s+
        stb $ff23
        sta 1,s
        puls cc,d,pc
; Gameplay directions use left/right/up/down = 1/2/4/8, smoke = 16.
; Use the same comparator transaction as the menu, preserving audio routing.
disk_game_joystick
        clr keys
        clra
        ldb #80
        jsr disk_audio_compare_joystick
        tsta
        bne disk_game_x_high
        lda #1
        sta keys
disk_game_x_high
        clra
        ldb #176
        jsr disk_audio_compare_joystick
        tsta
        beq disk_game_y_low
        lda #2
        sta keys
disk_game_y_low
        lda #1
        ldb #80
        jsr disk_audio_compare_joystick
        tsta
        bne disk_game_y_high
        lda keys
        ora #4
        sta keys
disk_game_y_high
        lda #1
        ldb #176
        jsr disk_audio_compare_joystick
        tsta
        beq disk_game_button
        lda keys
        ora #8
        sta keys
disk_game_button
        lda #$ff
        sta $ff02
        lda $ff00
        anda #5
        cmpa #5
        beq disk_game_joy_done
        lda keys
        ora #16
        sta keys
disk_game_joy_done
        rts
; Deterministic attract driving with a finite timeout and immediate key exit.
disk_attract_input
        lda keys
        bne disk_attract_exit
        ldd pres_idle
        addd #1
        std pres_idle
        cmpd #600
        bhs disk_attract_exit
        lsrb
        lsrb
        lsrb
        lsrb
        lsrb
        andb #3
        ldx #disk_attract_directions
        lda b,x
        sta keys
        lda #16
        sta pressed
        rts
disk_attract_exit
        clr keys
        clr pressed             ; do not let game-over's legacy restart consume Fire
        lda #4
        sta game_state
        rts
disk_attract_directions
        fcb 4,2,8,1
disk_audio_gate_end
        ifgt disk_audio_gate_end-(DISK_GATEWAYS+$200)
        error "Audio gateways exceed fixed RAM"
        endc
