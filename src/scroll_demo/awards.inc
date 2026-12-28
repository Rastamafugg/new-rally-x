; Phase 3 score, fuel and life helpers. Include at $C000 with DP=0.
; Parent owns these absolute bytes; score is six unpacked digits, MS digit first.
; fuel uses coarse units of ten native fuel steps (60 = 600, 10 = low warning).
; Routines clobber A/B/X and condition codes. No routine changes MMU or game state.
;
; awards_reset: new game; score=0, lives=3 (default bonus DIP), life state reset.
; awards_life: new life; ordinal/special reset and fuel restored to fuel_max.
; awards_tick: call once per active 60 Hz tick; applies round drain period.
; awards_flag: A=1 normal, 2 special, 3 lucky; decrements flags_left if nonzero.
; awards_tally: call once per tick while A=0; returns A=1 when current tally ends.
;               Handles final flag clear and nonfinal lucky tally; lucky restores fuel.
; awards_smoke: return A=1 and deduct 20 native fuel steps, else A=0.
; Approximation: lucky tally restores only fuel; elapsed/tier/empty state are not parent vars.
; Approximation: default extra-life schedule is 20,000 and 80,000; no DIP input is exposed.

fuel_max       equ 60
fuel_low       equ 10

aw_ordinal     equ $0310
aw_multiplier  equ $0311
aw_drain       equ $0312
aw_subfuel     equ $0313
aw_tally_mode  equ $0314
aw_tally_step  equ $0315
aw_tally_pts   equ $0316
aw_saved_fuel  equ $0317
aw_saved_sub   equ $0318
aw_life_bits   equ $0319
aw_count       equ $031a
aw_period      equ $031b

awards_reset
        ldx #score
        ldb #6
        clra
aw_reset_digit
        sta ,x+
        decb
        bne aw_reset_digit
        lda #3
        ifdef PHASE4_DISK
        adda pres_lives
        endc
        sta lives
        clr aw_life_bits
        jmp awards_life

awards_life
        clr aw_ordinal
        lda #1
        sta aw_multiplier
        lda #fuel_max
        sta fuel
        clr aw_subfuel
        clr aw_drain
        clr aw_tally_mode
        rts

; Divider periods are the round records' 1..19 frame values.
awards_tick
        tst fuel
        beq aw_tick_done
        ifdef PHASE4
        inc aw_drain
        lda aw_drain
        cmpa p4_params+1
        blo aw_tick_done
        bra aw_tick_sub
        endc
        ldb round_no
        beq aw_tick_round1
        cmpb #19
        bls aw_tick_index
        ldb #19
aw_tick_index
        decb
        ldx #aw_drain_periods
        lda b,x
        sta aw_period
        bra aw_tick_count
aw_tick_round1
        lda #9
        sta aw_period
aw_tick_count
        inc aw_drain
        lda aw_drain
        cmpa aw_period
        blo aw_tick_done
aw_tick_sub
        clr aw_drain
        inc aw_subfuel
        lda aw_subfuel
        cmpa #10
        blo aw_tick_done
        clr aw_subfuel
        dec fuel
        ifdef PHASE4_DISK
        lda fuel
        cmpa #fuel_low
        bne aw_tick_done
        AUD_CUE AUD_LOW
        endc
aw_tick_done
        rts

; Score the current life ordinal. A special doubles its own and later awards.
awards_flag
        pshs a
        cmpa #1
        blo aw_flag_reject
        cmpa #3
        bhi aw_flag_reject
        tst flags_left
        beq aw_flag_reject
        dec flags_left
        lda ,s
        cmpa #2
        ifdef PHASE4_DISK
        bne aw_flag_normal_sound
        AUD_CUE AUD_SPECIAL
        bra aw_flag_set_multiplier
aw_flag_normal_sound
        AUD_CUE AUD_FLAG
        bra aw_flag_special_done
aw_flag_set_multiplier
        else
        bne aw_flag_special_done
        endc
        lda #2
        sta aw_multiplier
aw_flag_special_done
        inc aw_ordinal
        lda aw_ordinal
        ldb aw_multiplier
        mul
        stb aw_count
aw_flag_score_loop
        tst aw_count
        beq aw_flag_tally
        jsr aw_add100
        dec aw_count
        bra aw_flag_score_loop
aw_flag_tally
        lda flags_left
        beq aw_flag_final
        lda ,s
        cmpa #3
        bne aw_flag_return
        lda fuel
        sta aw_saved_fuel
        lda aw_subfuel
        sta aw_saved_sub
        lda #1
        sta aw_tally_mode
        bra aw_flag_return
aw_flag_final
        lda #2
        sta aw_tally_mode
aw_flag_return
        leas 1,s
        rts
aw_flag_reject
        leas 1,s
        rts

; One fuel conversion group per call. Partial last groups score normally.
awards_tally
        tst aw_tally_mode
        lbeq aw_tally_done
        tst fuel
        ifdef PHASE4_DISK
        lbeq aw_tally_empty
        else
        beq aw_tally_empty
        endc
        lda round_no
        cmpa #4
        blo aw_tally_tier0
        cmpa #8
        blo aw_tally_tier1
        cmpa #12
        blo aw_tally_tier2
        lda #2
        sta aw_tally_step
        sta aw_tally_pts
        bra aw_tally_group
aw_tally_tier0
        lda #3
        sta aw_tally_step
        lda #1
        sta aw_tally_pts
        bra aw_tally_group
aw_tally_tier1
        lda #2
        sta aw_tally_step
        lda #1
        sta aw_tally_pts
        bra aw_tally_group
aw_tally_tier2
        lda #3
        sta aw_tally_step
        lda #2
        sta aw_tally_pts
aw_tally_group
        lda aw_tally_step
        sta aw_count
aw_tally_consume
        tst aw_count
        beq aw_tally_award
        tst fuel
        beq aw_tally_award
        inc aw_subfuel
        lda aw_subfuel
        cmpa #10
        blo aw_tally_step_done
        clr aw_subfuel
        dec fuel
aw_tally_step_done
        dec aw_count
        bra aw_tally_consume
aw_tally_award
        ifdef PHASE4_DISK
        AUD_CUE AUD_TALLY
        endc
        lda aw_tally_pts
        sta aw_count
aw_tally_score_loop
        tst aw_count
        beq aw_tally_after_group
        jsr aw_add10
        dec aw_count
        bra aw_tally_score_loop
aw_tally_after_group
        tst fuel
        bne aw_tally_more
        tst aw_subfuel
        bne aw_tally_more
aw_tally_empty
        lda aw_tally_mode
        cmpa #1
        bne aw_tally_finish
        lda aw_saved_fuel
        sta fuel
        lda aw_saved_sub
        sta aw_subfuel
aw_tally_finish
        clr aw_tally_mode
        lda #1
        rts
aw_tally_more
        clra
        rts
aw_tally_done
        lda #1
        rts

awards_smoke
        lda fuel
        cmpa #3
        blo aw_smoke_fail
        bhi aw_smoke_pay
        tst aw_subfuel
        bne aw_smoke_fail
aw_smoke_pay
        suba #2
        sta fuel
        ifdef PHASE4_DISK
        AUD_CUE AUD_SMOKE
        cmpa #fuel_low
        bhi aw_smoke_played
        cmpa #fuel_low-2
        bls aw_smoke_played
        AUD_CUE AUD_LOW
aw_smoke_played
        endc
        lda #1
        rts
aw_smoke_fail
        clra
        rts

; Increment score by ten or one hundred. Digits stay unpacked decimal.
aw_add10
        ldx #score+4
        bra aw_score_inc
aw_add100
        ldx #score+3
aw_score_inc
        inc ,x
aw_score_carry
        lda ,x
        cmpa #10
        blo aw_score_added
        clr ,x
        cmpx #score
        beq aw_score_overflow
        leax -1,x
        inc ,x
        bra aw_score_carry
aw_score_overflow
        lda #9
        ldx #score
        ldb #6
aw_score_max
        sta ,x+
        decb
        bne aw_score_max
aw_score_added
        jmp aw_check_lives

; Default schedule: one life at 20,000 and one at 80,000, once each per game.
aw_check_lives
        ifdef PHASE4_DISK
        jmp disk_bonus_check
        endc
        lda aw_life_bits
        bita #1
        bne aw_check_80k
        lda score
        bne aw_award_20k
        lda score+1
        cmpa #2
        blo aw_check_80k
aw_award_20k
        inc lives
        ifdef PHASE4_DISK
        AUD_CUE AUD_LIFE
        endc
        lda aw_life_bits
        ora #1
        sta aw_life_bits
aw_check_80k
        lda aw_life_bits
        bita #2
        bne aw_check_done
        lda score
        bne aw_award_80k
        lda score+1
        cmpa #8
        blo aw_check_done
aw_award_80k
        inc lives
        ifdef PHASE4_DISK
        AUD_CUE AUD_LIFE
        endc
        lda aw_life_bits
        ora #2
        sta aw_life_bits
aw_check_done
        rts

        ifdef PHASE4_DISK
; Thresholds are in ten-thousand units. Spec DIP 00 disables awards;
; 02/04/06 give 20K then 80/100/120K with 3 lives, 20/40/60K with 4.
disk_bonus_check
        lda pres_bonus
        beq aw_check_done
        ldb #2
        tst pres_lives
        beq disk_bonus_first
        tfr a,b
        lslb
disk_bonus_first
        lda #1
        bsr disk_bonus_threshold
        tst pres_lives
        bne aw_check_done
        ldb pres_bonus
        lslb
        addb #6
        lda #2
disk_bonus_threshold
        bita aw_life_bits
        bne aw_check_done
        pshs a,b
        lda score
        ldb #10
        mul
        addb score+1
        cmpb 1,s
        blo disk_bonus_no
        lda ,s
        ora aw_life_bits
        sta aw_life_bits
        inc lives
        AUD_CUE AUD_LIFE
disk_bonus_no
        puls a,b,pc
        endc

aw_drain_periods
        fcb 9,9,7,8,8,7,7,7,6,6,6,6,6,6,6,5,5,5,5
