; Page 54, mapped at $c000. All video writes target the hidden owner.
; State: 0 ready, 1 drive, 2 crash, 3 tally, 4 game over, 5 round two.
game_setup
        ifdef PHASE4
        jsr p4_init
        endc
        ifdef PHASE4_DISK
        lda #$ff
        jsr disk_audio_post
        lda #1
        sta aud_start_pending
        endc
        ldx #score
game_zero
        clr ,x+
        cmpx #game_flags+10
        blo game_zero
        jsr awards_reset
        ifdef PHASE4_DISK
        lda pres_round
        inca
        sta round_no
        else
        inc round_no
        endc
        jsr round_objects
        jsr game_life
        lda #170
        sta game_delay
        rts
round_objects
        ifdef PHASE4
        jmp p4_round
        else
        lda #10
        sta flags_left
        ldy #flag_table
        ldu #game_flags
install_flag
        lda 2,y
        sta ,u+
        lda 3,y
        sta MMU+2
        ldx 4,y
        ldd 6,y
        std ,x
        lda 8,y
        sta 2,x
        ldd 9,y
        std 128,x
        lda 11,y
        sta 130,x
        ldd 12,y
        std 256,x
        lda 14,y
        sta 258,x
        leay 33,y
        cmpu #game_flags+10
        blo install_flag
        rts
        endc
game_life
        jsr player_reset
        ifndef PHASE4
        jsr rival_reset
        jsr awards_life
        else
        jsr p4_life
        endc
        clr game_state
        clr game_dirty
        clr game_flash
        clr smoke_time
        clr game_smokes
        clr game_slow
        ifdef PHASE4
        ldx #game_clouds
clear_clouds
        clr ,x+
        cmpx #smoke_history+1
        blo clear_clouds
        else
        clr game_clouds
        clr game_clouds+3
        clr game_clouds+6
        endc
        ldd #544
        std game_speed
        lda #75
        sta game_delay
        lda #90
        sta game_grace
        rts
game_tick
        ifdef PHASE4
        lda pressed
        bita #$40
        beq p4_theme_ready
        lda hud_mode
        eora #1
        sta hud_mode
        inc game_cold
p4_theme_ready
        endc
        lda game_state
        cmpa #1
        lbeq game_drive
        tsta
        bne game_wait
        ifdef PHASE4
        jsr p4_start
        endc
        lda pressed
        bita #16
        bne game_go
        dec game_delay
        bne game_idle
game_go
        ifdef PHASE4_DISK
        jsr p4_audio_go
        endc
        inc game_state
        lda #1
        sta game_event
game_idle
        rts
game_wait
        cmpa #2
        bne test_tally
        dec game_delay
        bne game_idle
        ifdef PHASE4
        jmp p4_loss
        endc
        tst lives
        beq game_lost
        jsr game_life
        inc game_cold
        rts
game_lost
        ifdef PHASE4_DISK
        jsr p4_audio_record
        endc
        lda #4
        sta game_state
        lda #10
        sta game_event
        rts
test_tally
        ifdef PHASE4
        cmpa #5
        bne p4_not_banner
        dec game_delay
        bne p4_banner_wait
        clr game_state
p4_banner_wait
        rts
p4_not_banner
        endc
        cmpa #3
        beq game_tally
        lda pressed
        bita #16
        beq game_idle
        jsr game_setup
        inc game_cold
        rts
game_tally
        tst game_delay
        beq tally_step
        dec game_delay
        rts
tally_step
        jsr awards_tally
        tsta
        beq game_idle
        tst flags_left
        beq next_round
        lda #1
        sta game_state
        ldd #544
        std game_speed
        clr game_slow
        rts
next_round
        inc round_no
        jsr round_objects
        ifdef PHASE4_DISK
        tst p4_challenge
        beq disk_round_no_intro
        AUD_CUE AUD_INTRO
disk_round_no_intro
        endc
        jsr game_life
        inc game_cold
        lda #5
        sta game_state
        lda #9
        sta game_event
        rts

game_drive
        jsr awards_tick
        tst fuel
        bne drive_smoke
        inc game_slow
        lda game_slow
        anda #63
        bne drive_smoke
        ldd game_speed
        cmpd #192
        bls drive_smoke
        subd #32
        std game_speed
drive_smoke
        ifdef PHASE4
        jsr p4_tick
        else
        jsr smoke_tick
        jsr game_contact
        endc
        tst game_grace
        beq can_crash
        dec game_grace
        bra check_flags
can_crash
        tsta
        beq check_flags
        dec lives
        ifdef PHASE4_DISK
        lda #$ff
        jsr disk_audio_post
        AUD_CUE AUD_CRASH
        endc
        lda #2
        sta game_state
        lda #96
        sta game_delay
        lda #8
        sta game_event
        rts
check_flags
        ; Grid position rounded towards the segment origin at halfway.
        ldd cell_x
        std nearest
        lda progress
        cmpa #12
        bls search_flags
        ldb heading
        lslb
        ldx #directions
        ldd b,x
        adda nearest
        addb nearest+1
        std nearest
search_flags
        ifdef PHASE4
        ldd nearest
        cmpd p4_last_nearest
        bne p4_search_flags
        rts
p4_search_flags
        std p4_last_nearest
        endc
        ldu #game_flags
        ldy #flag_table
        ldd nearest
find_flag
        cmpd ,y
        beq flag_here
        leay 33,y
        leau 1,u
        cmpu #game_flags+10
        blo find_flag
        rts
flag_here
        lda ,u
        beq no_award
        clr ,u
        sta game_kind
        inca
        sta game_event
        sty game_patch
        lda #2
        sta game_dirty
        ifdef PHASE4_DISK
        ldd ,y
        std p4_x
        ldy #p4_object_tiles
        jsr p4_put_object
        else
        lda 3,y
        sta MMU+2
        ldx 4,y
        ldd #round_road*257
        std ,x
        sta 2,x
        std 128,x
        sta 130,x
        std 256,x
        sta 258,x
        endc
        lda game_kind
        jsr awards_flag
        tst flags_left
        bne lucky_test
        ifdef PHASE4_DISK
        jsr p4_audio_stop_drive
        AUD_CUE AUD_CLEAR
        endc
        lda #109
        sta game_delay
        bra begin_bonus
lucky_test
        lda game_kind
        cmpa #3
        bne no_award
        clr game_delay
begin_bonus
        lda #3
        sta game_state
no_award
        rts

game_repair
        tst game_dirty
        beq repair_done
        ldy game_patch
        leay 15,y
        tst parity
        beq repair_owner
        leay 9,y
repair_owner
        bsr repair_copy
        bsr repair_copy
        bsr repair_copy
        dec game_dirty
repair_done
        rts
repair_copy
        lda ,y+
        sta MMU+2
        inca
        sta MMU+3
        ldx ,y++
        ldd #$8888
        include "round_clear.inc"
        rts
        ifdef PHASE4
flag_table equ $1100
        else
flag_table
        includebin "round_flags.bin"
        endc
directions
        fcb 1,0,0,1,255,0,0,255
nearest equ $036a
game_kind equ $036c
        ifdef PHASE4
game_clouds equ $1470
cloud_slots equ 12
cloud_end equ game_clouds+3*cloud_slots
smoke_history equ cloud_end
        else
game_clouds equ $0370
        endc
        include "round_smoke.inc"
        include "round_display.inc"
        include "awards.inc"
        include "rival.inc"

        ifdef PHASE4
        include "phase4_game.inc"
        ifndef PHASE4_DISK
        include "phase4_hud_patch.inc"
        endc
        include "phase4_hud_aux.inc"
        endc
