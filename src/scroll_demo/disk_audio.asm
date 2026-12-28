        pragma nodollarlocal,6809
        include "disk_layout.inc"
        include "disk_audio_layout.inc"
        org $a000
        jmp audio_tick
        jmp audio_switch
        jmp audio_post

; The build supplies only fixed addresses from the disk executive.
audio_post
        jmp disk_audio_post

; NTSC uses 228 reference clocks per line and 262 lines per field.
; At 3.579545 MHz, the excess arcade tempo in Q0.16 is 747 per field. Service all elapsed fields
; before admitting foreground events and publishing one final mix.
audio_tick
        lda aud_source
        cmpa aud_active
        bne audio_apply_settings
        lda aud_wave
        cmpa aud_wave_active
        beq audio_clock
audio_apply_settings
        lbsr audio_switch
audio_clock
        lda fields
        tfr a,b
        suba aud_last_field
        stb aud_last_field
        sta aud_field_left
        beq audio_admit
audio_field
        lbsr audio_step
        ldd aud_fraction
        addd #747
        std aud_fraction
        bcc audio_field_done
        lbsr audio_step
audio_field_done
        dec aud_field_left
        bne audio_field
audio_admit
        tst aud_stop_all
        beq audio_admit_begin
        clr aud_stop_all
        ldu #aud_tracks
audio_stop_tracks
        clr ,u
        clr 5,u
        leau 8,u
        cmpu #aud_tracks_end
        blo audio_stop_tracks
audio_admit_begin
        ldx #aud_command
        ldy #audio_cues
        ldu #aud_tracks
audio_admit_next
        lda ,x
        beq audio_admit_skip
        clr ,x
        deca
        beq audio_start_track
        clr ,u
        clr 5,u
        bra audio_admit_skip
audio_start_track
        ; Update engine pitch without restarting its envelope.
        ldb 1,x
        cmpx #aud_command+2*AUD_ENGINE
        bne audio_restart_track
        andb #7
        stb 6,u
        tst ,u
        bne audio_admit_skip
audio_restart_track
        stb 6,u
        tfr x,d
        subb #aud_command&$ff
        lsrb
        pshs x
        ldx #aud_seen
        inc b,x
        ldd ,y
        std ,u
        bsr audio_next_note
        puls x
audio_admit_skip
        leax 2,x
        leay 4,y
        leau 8,u
        cmpu #aud_tracks_end
        blo audio_admit_next
        lbsr audio_mix_tracks
        lbra audio_publish

audio_step
        ldd aud_ticks
        addd #1
        std aud_ticks
        ldu #aud_tracks
        ldy #audio_cues
audio_step_next
        tst ,u
        beq audio_step_skip
        ldd 2,u
        subd #1
        std 2,u
        bne audio_step_skip
        bsr audio_next_note
audio_step_skip
        leay 4,y
        leau 8,u
        cmpu #aud_tracks_end
        blo audio_step_next
        rts

; A zero duration ends a one-shot or rewinds a loop. Notes are indexes
; into the generated hardware pitch table, with index zero used for rest.
audio_next_note
        ldx ,u
        ldd ,x++
        bne audio_note
        lda 2,y
        bita #$80
        beq audio_note_end
        ldx ,y
        ldd ,x++
audio_note
        std 2,u
        ldd ,x++
        std 4,u
        stx ,u
        rts
audio_note_end
        clra
        std ,u
        std 4,u
        rts

audio_mix_tracks
        clra
        clrb
        std aud_mixbuf
        std aud_mixbuf+2
        std aud_mixbuf+4
        std aud_priority
        clr aud_priority+2
        ldu #aud_tracks
        ldy #audio_cues
audio_mix_next
        ldd 4,u
        tstb
        beq audio_mix_skip
        pshs d
        ldb 2,y
        andb #3
        ldx #aud_priority
        lda 3,y
        cmpa b,x
        blo audio_mix_reject
        sta b,x
        lslb
        ldx #aud_mixbuf
        leax b,x
        puls d
        cmpu #aud_tracks+8*AUD_ENGINE
        bne audio_mix_octave
        adda 6,u
audio_mix_octave
        tst aud_octave
        beq audio_mix_gain
        suba #12
audio_mix_gain
        pshs a
        lda aud_mix
        beq audio_mix_store
        deca
        cmpa #0
        beq audio_mix_music
        lda 2,y
        bita #3
        bne audio_mix_store
        bra audio_mix_quiet
audio_mix_music
        lda 2,y
        bita #3
        beq audio_mix_store
audio_mix_quiet
        lsrb
audio_mix_store
        puls a
        std ,x
        bra audio_mix_skip
audio_mix_reject
        leas 2,s
audio_mix_skip
        leay 4,y
        leau 8,u
        cmpu #aud_tracks_end
        blo audio_mix_next
        rts

        include "disk_audio_hw.inc"
        include "disk_audio_data.inc"
audio_end
        ifgt audio_end-$c000
        error "Audio engine exceeds page 32"
        endc
