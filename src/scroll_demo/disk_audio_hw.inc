; Driver switching runs with FIRQ masked. Old sound is silenced while its
; SCS slot is still selected. CTS (the cartridge ROM slot) never changes.
audio_switch
        pshs cc
        orcc #$40
        clr $ff93
        lda $ff93
        lda #$6c
        sta $ff90
        clr aud_ssc_pending
        clr aud_level
        clr aud_step
        clr aud_step+1
        ldd #disk_spurious
        std aud_firq_jump+1
        lbsr audio_mute
        lda aud_source
        cmpa #7
        bhs audio_fallback
        jsr disk_audio_source_bit
        bitb aud_mask
        beq audio_fallback
        sta aud_active
        lbsr audio_slot
        lda aud_active
        beq audio_init_gmc
        cmpa #aud_off
        beq audio_switch_done
        blo audio_init_sampled
        lbsr audio_route_cart
        lda aud_active
        cmpa #6
        bne audio_init_ay
        lbsr audio_ssc_reset
        lda fields
        sta aud_ssc_field
        inc aud_ssc_pending
        bra audio_switch_done
audio_init_ay
        bsr audio_init_psg
        bra audio_switch_done
audio_init_psg
        lbsr audio_mute_ay
        bcs audio_hw_done
        ldd #$3807              ; disable noise, enable tone on all channels
        lbra audio_ay_write
audio_init_gmc
        lbsr audio_route_cart
        lbsr audio_mute_gmc
        bra audio_switch_done
audio_init_sampled
        lbsr audio_sampled_init
        bra audio_switch_done
audio_fallback
        lda #aud_off
        sta aud_source
        sta aud_active
        lbsr audio_slot
audio_switch_done
        lda aud_wave
        sta aud_wave_active
        ldd #0
        std aud_shadow
        std aud_shadow+2
        std aud_shadow+4
        puls cc,pc

audio_slot
        tst aud_mpi
        beq audio_hw_done
        ldx #aud_slots
        ldb a,x
        bpl audio_slot_set
        ldb aud_saved_slot
        andb #3
audio_slot_set
        lda $ff7f
        anda #$fc
        pshs b
        ora ,s+
        sta $ff7f
audio_hw_done
        rts

audio_route_cart
        lda #$34
        sta $ff01
        lda #$3c
        sta $ff03
        sta $ff23
        rts

audio_mute
        lda aud_active
        beq audio_mute_gmc
        cmpa #aud_off
        beq audio_hw_done
        blo audio_mute_sampled
        cmpa #6
        beq audio_ssc_reset
audio_mute_ay
        ldd #$0008
        bsr audio_ay_write
        bcs audio_hw_done
        ldd #$0009
        bsr audio_ay_write
        bcs audio_hw_done
        ldd #$000a
        bra audio_ay_write
audio_mute_gmc
        lda #$9f
        bsr audio_gmc_write
        lda #$bf
        bsr audio_gmc_write
        lda #$df
        bsr audio_gmc_write
        lda #$ff
audio_gmc_write
        sta $ff41
        ; At 1.79 MHz these NOPs and JSR/RTS allow >32 clocks at 3.58 MHz.
        nop
        nop
        nop
        nop
        rts
audio_mute_sampled
        cmpa #1
        bne audio_mute_analog
        lda $ff22
        anda #$fd
        sta $ff22
        rts
audio_mute_analog
        cmpa #2
        bne audio_mute_orch
        lda $ff20
        anda #3
        ora #$80
        sta $ff20
        rts
audio_mute_orch
        ldd #$8080
        std $ff7a
        rts

; AY direct and SSC share address/value pairs (A=value, B=register).
audio_ay_write
        pshs a
        lda aud_active
        cmpa #6
        puls a
        beq audio_ssc_pair
        stb $ff5c
        sta $ff5d
        andcc #$fe
        rts
audio_ssc_pair
        pshs a
        tfr b,a
        bsr audio_ssc_send
        puls a
        bcs audio_ssc_done
audio_ssc_send
        ldb #0
audio_ssc_wait
        tst $ff7e
        bmi audio_ssc_ready
        decb
        bne audio_ssc_wait
        orcc #1
audio_ssc_done
        rts
audio_ssc_ready
        sta $ff7e
        andcc #$fe
        rts
audio_ssc_reset
        lda #1
        sta $ff7d
        clr $ff7d
        andcc #$fe
        rts

audio_publish
        tst aud_ssc_pending
        beq audio_publish_active
        ; The PIC can report ready before it accepts direct-register mode.
        ; Keep the mixer and field clock running while the hardware settles.
        lda fields
        suba aud_ssc_field
        cmpa #aud_ssc_settle
        lblo audio_hw_done
        lda #$af
        lbsr audio_ssc_send
        bcs audio_pub_failed
        lbsr audio_init_psg
        bcs audio_pub_failed
        clr aud_ssc_pending
audio_publish_active
        lda aud_active
        cmpa #aud_off
        lbeq audio_hw_done
        blo audio_publish_lower
        bra audio_publish_psg
audio_publish_lower
        tsta
        lbne audio_publish_sample
audio_publish_psg
        clr aud_pub_chan
        ldy #aud_mixbuf
        ldu #aud_shadow
audio_pub_next
        ldd ,y++
        cmpd ,u
        beq audio_pub_skip
        std ,u
        std aud_pub_mix
        ldb #6
        mul
        ldx #audio_pitches
        leax d,x
        tst aud_active
        bne audio_pub_ay
        bsr audio_pub_gmc
        bra audio_pub_skip
audio_pub_ay
        bsr audio_pub_ay_channel
        bcs audio_pub_failed
audio_pub_skip
        leau 2,u
        inc aud_pub_chan
        lda aud_pub_chan
        cmpa #3
        blo audio_pub_next
        rts
audio_pub_failed
        ; Reset immediately and park at Off. No timer or stale PSG shadow
        ; can survive a partly transmitted SSC register pair.
        lda #aud_off
        sta aud_source
        lbra audio_switch

audio_pub_gmc
        lda aud_pub_chan
        lsla
        lsla
        lsla
        lsla
        lsla
        ora #$80
        pshs a
        tst aud_pub_mix+1
        beq audio_gmc_volume
        ldd ,x
        andb #15
        orb ,s
        tfr b,a
        lbsr audio_gmc_write
        ldd ,x
        lsra
        rorb
        lsra
        rorb
        lsra
        rorb
        lsra
        rorb
        tfr b,a
        lbsr audio_gmc_write
audio_gmc_volume
        lda #15
        suba aud_pub_mix+1
        ora #$10
        ora ,s+
        lbra audio_gmc_write

audio_pub_ay_channel
        tst aud_pub_mix+1
        beq audio_ay_volume
        ldb aud_pub_chan
        lslb
        lda 3,x
        lbsr audio_ay_write
        bcs audio_ay_channel_done
        ldb aud_pub_chan
        lslb
        incb
        lda 2,x
        lbsr audio_ay_write
        bcs audio_ay_channel_done
audio_ay_volume
        ldb aud_pub_chan
        addb #8
        lda aud_pub_mix+1
        lbra audio_ay_write
audio_ay_channel_done
        rts

audio_publish_sample
        ; Single oscillator goes to the highest-priority pitched voice.
        ldx #aud_mixbuf
        lda aud_mix
        beq audio_sample_balanced
        deca
        bne audio_sample_prefer_sfx
        tst aud_mixbuf+1
        bne audio_sample_selected
        bra audio_sample_balanced
audio_sample_prefer_sfx
        lda aud_priority+1
        ora aud_priority+2
        beq audio_sample_selected
        ldx #aud_mixbuf+2
        lda aud_priority+2
        cmpa aud_priority+1
        blo audio_sample_selected
        ldx #aud_mixbuf+4
        bra audio_sample_selected
audio_sample_balanced
        lda aud_priority+1
        cmpa aud_priority
        bls audio_sample_check_sfx
        leax 2,x
audio_sample_check_sfx
        lda aud_priority+2
        cmpa aud_priority
        blo audio_sample_selected
        cmpa aud_priority+1
        blo audio_sample_selected
        ldx #aud_mixbuf+4
audio_sample_selected
        ldd ,x
        cmpd aud_shadow
        lbeq audio_hw_done
        std aud_shadow
        pshs cc
        orcc #$40
        lda aud_active
        cmpa #1
        beq audio_sample_pb1
        ; Triangle uses a folded phase in 0..127. Scale the multiply by
        ; two and center both waveforms around the same midpoint.
        lslb
        lslb
        lslb
        lda aud_wave
        beq audio_sample_bias
        lsrb
audio_sample_bias
        stb aud_level
        tst aud_wave
        bne audio_sample_half
        lsrb
audio_sample_half
        lsrb
        lda #$80
        pshs b
        suba ,s+
        bra audio_sample_pitch
audio_sample_pb1
        clra
        tstb
        beq audio_sample_pb1_store
        lda #2
audio_sample_pb1_store
        sta aud_level
        bra audio_sample_step
audio_sample_pitch
        sta aud_bias
audio_sample_step
        lda ,x
        ldb #6
        mul
        ldx #audio_pitches
        leax d,x
        ldd 4,x
        std aud_step
        puls cc,pc

audio_sampled_init
        clr aud_phase
        clr aud_phase+1
        lda #$80
        sta aud_bias
        lda aud_active
        deca
        beq audio_install_pb1
        deca
        beq audio_install_dac
        lbsr audio_route_cart
        ldx #firq_orch_triangle
        ldb #firq_orch_triangle_end-firq_orch_triangle
        tst aud_wave
        beq audio_install_template
        ldx #firq_orch_square
        ldb #firq_orch_square_end-firq_orch_square
        bra audio_install_template
audio_install_dac
        lda #$34
        sta $ff01
        sta $ff03
        lda #$30
        sta $ff21
        lda $ff20
        ora #$fc
        sta $ff20
        lda #$34
        sta $ff21
        lda #$3c
        sta $ff23
        ldx #firq_dac_triangle
        ldb #firq_dac_triangle_end-firq_dac_triangle
        tst aud_wave
        beq audio_install_template
        ldx #firq_dac_square
        ldb #firq_dac_square_end-firq_dac_square
        bra audio_install_template
audio_install_pb1
        lda #$30
        sta $ff23
        lda $ff22
        ora #2
        sta $ff22
        lda #$34
        sta $ff23
        ldx #firq_pb1
        ldb #firq_pb1_end-firq_pb1
audio_install_template
        ldy #aud_firq
audio_copy_firq
        lda ,x+
        sta ,y+
        decb
        bne audio_copy_firq
        lda aud_active
        lbsr audio_mute_sampled
        ldd #aud_firq
        std aud_firq_jump+1
        lda #$20
        sta $ff91
        ldd #893                ; 3.579545 MHz / 4000 Hz, less two timer counts
        stb $ff95
        sta $ff94
        lda $ff93
        lda #$20
        sta $ff93
        lda #$7c
        sta $ff90
        rts

; Position-independent handlers. FIRQ stacks only CC and PC.
FIRQ_TEMPLATE macro
        pshs d
        lda $ff93
        ldd aud_phase
        addd aud_step
        std aud_phase
        ifeq \1-1
        ldb $ff22
        andb #$fd
        tsta
        bpl @write
        orb aud_level
@write
        stb $ff22
        else
        ifeq \2
        tsta
        bpl @folded
        coma
@folded
        ldb aud_level
        mul
        else
        lsla
        lda #0
        sbca #0
        anda aud_level
        endc
        adda aud_bias
        ifeq \1-2
        anda #$fc
        pshs a
        lda $ff20
        anda #3
        ora ,s+
        sta $ff20
        else
        tfr a,b
        std $ff7a
        endc
        endc
        puls d
        rti
        endm
firq_pb1
        FIRQ_TEMPLATE 1,0
firq_pb1_end
        ifgt firq_pb1_end-firq_pb1-48
        error "FIRQ template exceeds the reserved 48 bytes"
        endc
firq_dac_triangle
        FIRQ_TEMPLATE 2,0
firq_dac_triangle_end
        ifgt firq_dac_triangle_end-firq_dac_triangle-48
        error "FIRQ template exceeds the reserved 48 bytes"
        endc
firq_dac_square
        FIRQ_TEMPLATE 2,1
firq_dac_square_end
        ifgt firq_dac_square_end-firq_dac_square-48
        error "FIRQ template exceeds the reserved 48 bytes"
        endc
firq_orch_triangle
        FIRQ_TEMPLATE 3,0
firq_orch_triangle_end
        ifgt firq_orch_triangle_end-firq_orch_triangle-48
        error "FIRQ template exceeds the reserved 48 bytes"
        endc
firq_orch_square
        FIRQ_TEMPLATE 3,1
firq_orch_square_end
        ifgt firq_orch_square_end-firq_orch_square-48
        error "FIRQ template exceeds the reserved 48 bytes"
        endc
