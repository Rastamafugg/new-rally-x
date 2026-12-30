; Fixed addresses shared by the loader, executive and banked audio engine.
aud_mask        equ DISK_SETTINGS
aud_source      equ aud_mask+1
aud_wave        equ aud_mask+2
aud_octave      equ aud_mask+3
aud_mix         equ aud_mask+4
aud_mpi         equ aud_mask+5
aud_saved_slot  equ aud_mask+6
aud_slots       equ aud_mask+7
aud_settings_end equ aud_slots+7
aud_internal    equ $16         ; PB1, DAC, Off
aud_off         equ 4

aud_command     equ DISK_AUDIO_STATE ; 16 [command,param] mailboxes
aud_stop_all    equ aud_command+32
aud_last_field  equ aud_stop_all+1
aud_fraction    equ aud_last_field+1
aud_active      equ aud_fraction+2
aud_mixbuf      equ aud_active+1    ; 3 [note,level] pairs
aud_shadow      equ aud_mixbuf+6
aud_priority    equ aud_shadow+6
aud_field_left  equ aud_priority+3
aud_pub_chan    equ aud_field_left+1
aud_pub_mix     equ aud_pub_chan+1
aud_credit_keys equ aud_pub_mix+2
aud_start_pending equ aud_credit_keys+1
aud_record      equ aud_start_pending+1 ; six unpacked digits
aud_wave_active equ aud_record+6
aud_ssc_pending equ aud_wave_active+1
aud_ssc_field   equ aud_ssc_pending+1
aud_ssc_settle  equ 4               ; video field edges after reset release
aud_ticks       equ $0f10
aud_seen        equ aud_ticks+2     ; accepted starts per cue (mod 256)
aud_tracks      equ aud_seen+16     ; 16 [next,duration,note,level,param,pad]
aud_tracks_end  equ aud_tracks+16*8

aud_firq        equ $fe90
aud_phase       equ $fec0
aud_step        equ $fec2
aud_level       equ $fec4
aud_bias        equ $fec5
aud_firq_jump   equ $fef4

AUD_CRASH       equ $00
AUD_INTRO       equ $01
AUD_CHALLENGE   equ $02
AUD_COIN        equ $03
AUD_ENGINE      equ $04
AUD_LIFE        equ $05
AUD_FLAG        equ $06
AUD_TALLY       equ $07
AUD_LOW         equ $08
AUD_RECORD      equ $09
AUD_NORMAL      equ $0a
AUD_CLEAR       equ $0b
AUD_SERVICE     equ $0c
AUD_SMOKE       equ $0d
AUD_SPECIAL     equ $0e
AUD_START       equ $0f

        ifge aud_ssc_field-aud_ticks
        error "Audio settings state overlaps sequencer state"
        endc
        ifgt aud_tracks_end-$1000
        error "Audio state exceeds fixed RAM"
        endc

; Fire a parameterless cue without disturbing game registers or flags.
AUD_CUE macro
        pshs d,cc
        ldd #\1*256
        jsr disk_audio_post
        puls d,cc
        endm
