; Phase 4 game-page extensions. Actor records remain live without a sprite.
p4_init
        clr p4_busy
        clr game_cold
        ldx #$0380
p4_init_state
        clr ,x+
        cmpx #$0400
        blo p4_init_state
        ldx #$0500
p4_init_sides
        clr ,x+
        cmpx #$0b00
        blo p4_init_sides
        lda #1
        sta p4_players
        ldd #$ace1
        std p4_seed
        rts
p4_round
        inc p4_busy
        lda round_no
        cmpa #20
        blo p4_difficulty_ready
        suba #20
        anda #3
        adda #16
p4_difficulty_ready
        sta p4_difficulty
        deca
        ldb #8
        mul
        ldx #p4_round_table
        leax d,x
        ldu #p4_params
        ldb #8
p4_copy_params
        lda ,x+
        sta ,u+
        decb
        bne p4_copy_params
        lda round_no
        anda #3
        cmpa #3
        bne p4_normal
        lda #1
        bra p4_kind
p4_normal
        clra
p4_kind
        sta p4_challenge
        clr p4_tier
        clr p4_tier_time
        clr p4_tier_time+1
        jsr p4_decode
        jsr p4_place
        jsr p4_install
        lda #10
        sta flags_left
        rts

; 16-bit Galois LFSR, period 65535, nonzero seed. A/B = next state.
p4_random
        ldd p4_seed
        lsra
        rorb
        bcc p4_random_store
        eora #$b4
p4_random_store
        std p4_seed
        rts

p4_place
        ; Rocks select from the extracted 16-entry candidate table.
        lda p4_maze
        ldb #0
        addd #p4_maps+224
        std p4_ptr
        clr p4_count
p4_rock_attempt
        lda p4_count
        cmpa p4_params+3
        bhs p4_flags_begin
        jsr p4_random
        andb #15
        lslb
        ldx p4_ptr
        abx
        ldd ,x
        std p4_candidate
        ldx #p4_rocks
        ldb p4_count
        lslb
        abx
        stx p4_limit
        ldx #p4_rocks
        lda #3
        jsr p4_separated
        tsta
        beq p4_rock_attempt
        ldx p4_limit
        ldd p4_candidate
        std ,x
        inc p4_count
        bra p4_rock_attempt
p4_flags_begin
        clr p4_count
p4_flag_attempt
        jsr p4_random
        anda #31
        sta p4_candidate
        andb #63
        cmpb #56
        bhs p4_flag_attempt
        stb p4_candidate+1
        ; Keep each mutable 3x3 object inside one mirrored strip.
        tfr b,a
        ldb #3
        mul
        andb #31
        cmpb #26
        bhi p4_flag_attempt
        ldd p4_candidate
        jsr p4_wall
        tsta
        bne p4_flag_attempt
        ; Strict source anchor limits: |dx|<5 AND |dy|<5 rejects.
        ldx #p4_anchors
        ldu #p4_anchors+4
        stu p4_limit
        lda #5
        jsr p4_separated
        tsta
        beq p4_flag_attempt
        ldx #p4_positions
        ldb p4_count
        lslb
        abx
        stx p4_limit
        ldx #p4_positions
        lda #4
        jsr p4_separated
        tsta
        beq p4_flag_attempt
        ldx #p4_rocks
        ldb p4_params+3
        lslb
        abx
        stx p4_limit
        ldx #p4_rocks
        lda #3
        jsr p4_separated
        tsta
        beq p4_flag_attempt
        ldb p4_count
        lslb
        ldx #p4_positions
        abx
        ldd p4_candidate
        std ,x
        inc p4_count
        lda p4_count
        cmpa #10
        lblo p4_flag_attempt
        rts
; X..limit pair list, A=strict distance. Return A=1 accepted.
p4_separated
        sta p4_k
p4_sep_loop
        cmpx p4_limit
        bhs p4_sep_ok
        lda p4_candidate
        suba ,x
        bpl p4_sep_x
        nega
p4_sep_x
        cmpa p4_k
        bhs p4_sep_next
        lda p4_candidate+1
        suba 1,x
        bpl p4_sep_y
        nega
p4_sep_y
        cmpa p4_k
        blo p4_sep_fail
p4_sep_next
        leax 2,x
        bra p4_sep_loop
p4_sep_fail
        clra
        rts
p4_sep_ok
        lda #1
        rts

p4_install
        ; Install hazard tiles first, then build the mutable flag records.
        clr p4_count
p4_install_rock
        lda p4_count
        cmpa p4_params+3
        bhs p4_install_flags
        lsla
        ldx #p4_rocks
        ldd a,x
        std p4_x
        ldy #p4_object_tiles+27
        ; Setup occupancy remains resident; 2 marks a placed rock.
        lda p4_y
        ldb #32
        mul
        addb p4_x
        adca #0
        ldx #$1800
        leax d,x
        lda #2
        sta ,x
        jsr p4_put_object
        inc p4_count
        bra p4_install_rock
p4_install_flags
        clr p4_count
        ldu #flag_table
p4_install_flag
        lda p4_count
        lsla
        ldx #p4_positions
        ldd a,x
        std p4_x
        std ,u
        lda #1
        ldb p4_count
        cmpb #8
        blo p4_flag_kind
        lda #4
        beq p4_flag_kind
        cmpb #8
        beq p4_flag_kind
        lda #2
p4_flag_kind
        sta p4_k
        cmpa #4
        bne p4_kind_native
        lda #3
p4_kind_native
        sta 2,u
        ldx #game_flags
        sta b,x
        lda p4_k
        ldb #9
        mul
        ldy #p4_object_tiles
        leay d,y
        jsr p4_put_object
        ifdef PHASE4_DISK
        ; Preserve the flag record's position, kind and bitmap repair data.
        ; Tile IDs are addressed from the cell coordinates at pickup.
        clr 3,u
        clr 4,u
        clr 5,u
        else
        ; p4_put leaves MMU2 on the object's last tile row.
        lda p4_y
        ldb #3
        mul
        stb p4_ty
        lsrb
        lsrb
        lsrb
        lsrb
        lsrb
        lsrb
        addb #48
        stb 3,u
        lda p4_ty
        anda #63
        ldb #128
        mul
        addd #$4000
        pshs d
        lda p4_x
        ldb #3
        mul
        addd ,s++
        std 4,u
        endc
        ldx #p4_object_tiles
        lda p4_k
        ldb #9
        mul
        leax d,x
        ldd ,x
        std 6,u
        lda 2,x
        sta 8,u
        ldd 3,x
        std 9,u
        lda 5,x
        sta 11,u
        ldd 6,x
        std 12,u
        lda 8,x
        sta 14,u
        leau 15,u
        clr p4_parity
p4_meta_parity
        clr p4_align
p4_meta_align
        lda p4_parity
        eora p4_align
        ldb #32
        mul
        addb p4_ty
        andb #63
        stb p4_row
        jsr p4_meta_copy
        lda p4_row
        cmpa #29
        bhs p4_meta_next
        lda -3,u
        adda #16
        sta ,u+
        ldd -3,u
        std ,u++
p4_meta_next
        inc p4_align
        lda p4_align
        cmpa #2
        blo p4_meta_align
        inc p4_parity
        lda p4_parity
        cmpa #2
        blo p4_meta_parity
        inc p4_count
        lda p4_count
        cmpa #10
        lblo p4_install_flag
        rts
p4_meta_copy
        lda p4_align
        ldb #24
        mul
        pshs b
        lda p4_row
        lsra
        lsra
        adda ,s+
        sta ,u+
        lda p4_row
        anda #3
        ldb #8
        mul
        tfr b,a
        clrb
        addd #$4008
        subb p4_align
        pshs d
        lda p4_x
        ldb #12
        mul
        addd ,s++
        std ,u++
        rts

p4_life
        jsr p4_clear_effects
        bra p4_life_effects_clear
p4_clear_effects
        lda #59
        sta MMU+2
        ldx #$4000
p4_clear_fx_owner
        clr 292,x
        leax 304,x
        cmpx #$4000+13*304
        bne p4_fx_no_gap
        ldx #$5000
p4_fx_no_gap
        cmpx #$5000+13*304
        blo p4_clear_fx_owner
        clr p4_fx_drawn
        rts
p4_life_effects_clear
        ldd #$ffff
        std p4_last_nearest
        lda #9
        sta p4_player_pose
        tst p4_resume
        bne p4_life_fuel_kept
        jsr awards_life
p4_life_fuel_kept
        clr p4_resume
        clr p4_index
        ldu #p4_rivals
p4_spawn
        lda p4_index
        ldx #p4_spawn_x
        lda a,x
        sta rv_cell_x
        sta 6,u
        ldb #24
        mul
        addd #4
        std ,u
        lda #52
        ldb p4_index
        cmpb #5
        blo p4_spawn_y
        lda #1
p4_spawn_y
        sta 7,u
        ldb #24
        mul
        addd #4
        std 2,u
        lda #3
        sta 4,u
        lda #9
        sta 11,u
        clr 5,u
        clr 8,u
        clr 9,u
        clr 10,u
        clr 12,u
        clr 13,u
        leau 16,u
        inc p4_index
        lda p4_index
        cmpa #7
        blo p4_spawn
        rts

        ifdef PHASE4_DISK
p4_audio_go
        tst aud_start_pending
        beq p4_audio_bgm
        clr aud_start_pending
        AUD_CUE AUD_START
p4_audio_bgm
        lda #AUD_NORMAL
        tst p4_challenge
        beq p4_audio_bgm_ready
        lda #AUD_CHALLENGE
p4_audio_bgm_ready
        clrb
        jmp disk_audio_post

p4_audio_stop_drive
        ldd #$fe00+AUD_NORMAL
        jsr disk_audio_post
        ldb #AUD_CHALLENGE
        jsr disk_audio_post
        ldb #AUD_LOW
        jsr disk_audio_post
        ldb #AUD_ENGINE
        jmp disk_audio_post

p4_audio_record
        ldx #score
        ldy #aud_record
p4_audio_record_compare
        lda ,x+
        cmpa ,y+
        bhi p4_audio_record_new
        blo p4_audio_record_done
        cmpx #score+6
        blo p4_audio_record_compare
p4_audio_record_done
        rts
p4_audio_record_new
        ldx #score
        ldy #aud_record
p4_audio_record_copy
        ldd ,x++
        std ,y++
        cmpx #score+6
        blo p4_audio_record_copy
        AUD_CUE AUD_RECORD
        rts
        endc

p4_tick
        ifdef PHASE4_DISK
        lda #AUD_ENGINE
        ldb game_speed
        andb #7
        jsr disk_audio_post
        endc
        clr p4_hit
        tst p4_challenge
        bne p4_no_smoke
        jsr smoke_tick
p4_no_smoke
        tst p4_challenge
        beq p4_update_tier
        lda fuel
        cmpa #1
        bls p4_wake
        clra
        clrb
        std p4_rspeed
        bra p4_rival_begin
p4_update_tier
        inc p4_tier_time
        lda p4_tier_time
        cmpa #32
        blo p4_tier_ready
        clr p4_tier_time
        inc p4_tier_time+1
        lda p4_tier_time+1
        cmpa p4_params+2
        blo p4_tier_ready
        clr p4_tier_time+1
        lda p4_tier
        cmpa #2
        bhs p4_tier_ready
        inc p4_tier
p4_tier_ready
        ldx #p4_params+5
        ldb p4_tier
        ldb b,x
        ldx #p4_speed_table
        abx
        lda flags_left
        cmpa #2
        bhi p4_normal_rival_speed
        ldd 4,x
        bra p4_rival_speed_ready
p4_normal_rival_speed
        ldd ,x
p4_rival_speed_ready
        std p4_rspeed
        tst fuel
        beq p4_player_speed_done
        ldd 2,x
        std game_speed
p4_player_speed_done
        bra p4_rival_begin
p4_wake
        ldd #768
        std p4_rspeed
p4_rival_begin
        ldd p4_rspeed
        lbeq p4_player_rock
        lda cell_x
        sta rv_target_x
        lda cell_y
        sta rv_target_y
        lda progress
        cmpa #12
        blo p4_target_ready
        lda heading
        beq p4_target_right
        cmpa #1
        beq p4_target_down
        cmpa #2
        beq p4_target_left
        dec rv_target_y
        bra p4_target_ready
p4_target_right
        inc rv_target_x
        bra p4_target_ready
p4_target_down
        inc rv_target_y
        bra p4_target_ready
p4_target_left
        dec rv_target_x
p4_target_ready
        clr smoke_time
        lda p4_params
        sta p4_index
        ldu #p4_rivals
        tst p4_challenge
        lbne p4_challenge_loop
p4_rival_loop
        stu p4_ptr
        clr smoke_time
        lda 5,u
        pshs a
        bne p4_direct_move
        ldx #game_clouds
p4_direct_cloud
        tst ,x
        beq p4_direct_cloud_next
        jsr p4_cloud_hit
        tsta
        beq p4_direct_cloud_next
        lda #$ff
        sta ,x
        lda #1
        sta smoke_time
        bra p4_direct_move
p4_direct_cloud_next
        leax 3,x
        cmpx #cloud_end
        blo p4_direct_cloud
p4_direct_move
        jsr p4_rival_tick
        puls b
        tstb
        beq p4_rival_hit
        tst 5,u
        bne p4_rival_hit
        pshs a
        jsr p4_release_cloud
        puls a
        bra p4_rival_hit
p4_cloud_hit
        lda 1,x
        ldb #24
        mul
        addd #16
        subd ,u
        cmpd #24
        bhi p4_cloud_miss
        lda 2,x
        ldb #24
        mul
        addd #16
        subd 2,u
        cmpd #24
        bhi p4_cloud_miss
        lda #1
        rts
p4_cloud_miss
        clra
        rts
p4_release_cloud
        ldx #game_clouds
p4_release_scan
        lda ,x
        cmpa #$ff
        bne p4_release_next
        jsr p4_cloud_hit
        tsta
        beq p4_release_next
        ; Arcade $0185-$01EB erases this actor's 3x3 smoke patch when
        ; its lifecycle reaches zero. Waiting for every overlapping
        ; rival lets later contacts keep a shared cloud pinned forever.
        clr ,x
        rts
p4_release_next
        leax 3,x
        cmpx #cloud_end
        blo p4_release_scan
        rts
p4_rival_hit
        ; Freeze the collision result with each actor during the crash.
        sta 12,u
        ora p4_hit
        sta p4_hit
        tst 5,u
        bne p4_rival_save
        tst p4_params+3
        beq p4_rival_save
        lda 8,u
        cmpa #4
        blo p4_rival_cell_check
        cmpa #12
        blo p4_rival_save
        cmpa #16
        bhs p4_rival_save
p4_rival_cell_check
        lda 6,u
        ldb 7,u
        std p4_candidate
        lda 8,u
        cmpa #12
        blo p4_rock_nearest
        ldb 4,u
        lslb
        ldx #directions
        ldd b,x
        adda p4_candidate
        addb p4_candidate+1
        bra p4_rock_nearest_ready
p4_rock_nearest
        ldd p4_candidate
p4_rock_nearest_ready
        jsr p4_on_rock
        tsta
        beq p4_rival_save
        lda 4,u
        eora #2
        sta 4,u
        lda #24
        suba 8,u
        sta 8,u
        ldb 4,u
        lslb
        ldx #directions
        ldd b,x
        nega
        negb
        adda 6,u
        addb 7,u
        std 6,u
        lda #8
        sta 5,u
        inc p4_knocks
p4_rival_save
        leau 16,u
        dec p4_index
        beq p4_player_rock
        tst p4_challenge
        lbne p4_challenge_loop
        lbra p4_rival_loop
p4_challenge_loop
        stu p4_ptr
        lda #3
        sta rv_steps
        jsr p4_rv_step
        lbra p4_rival_hit
p4_player_rock
        tst p4_params+3
        beq p4_no_player_rock
        lda cell_x
        ldb cell_y
        jsr p4_on_rock
        ora p4_hit
        rts
p4_no_player_rock
        lda p4_hit
        rts
p4_on_rock
        pshs a
        tfr b,a
        ldb #32
        mul
        addb ,s+
        adca #0
        ldx #$1800
        lda d,x
        cmpa #2
        beq p4_rock_hit
p4_no_rock
        clra
        rts
p4_rock_hit
        lda #1
        rts
p4_project
        lda #255
        sta car_state+3
        sta car_state+6
        sta car_state+9
        sta car_state+12
        sta car_state+15
        clr p4_slots
        ldx #car_state+15
        stx p4_slot_ptr
        clr p4_overflow
        lda p4_params
        sta p4_index
        ldu #p4_rivals
p4_project_actor
        lda game_state
        cmpa #2
        bne p4_project_visible
        tst 12,u
        lbne p4_project_next
p4_project_visible
        ; Eligibility is the visible 208-pixel sprite origin window.
        ldd 2,u
        subd view_y
        cmpd #208
        lbhi p4_project_next
        stb p4_candidate
        ldd ,u
        subd view_x
        clr p4_candidate+2
        tst hud_mode
        bne p4_project_dark
        cmpd #304
        lbhi p4_project_next
        tsta
        beq p4_project_xready
        lda #$80
        sta p4_candidate+2
        bra p4_project_xready
p4_project_dark
        cmpd #208
        lbhi p4_project_next
p4_project_xready
        stb p4_candidate+1
        lda p4_slots
        cmpa #5
        bhs p4_full
        ; Arcade scans vacant slots from 6 down to 1; player owns slot 1.
        ldx p4_slot_ptr
        ldd p4_candidate
        std ,x
        lda 4,u
        tfr a,b
        lda 11,u
        ldb game_state
        cmpb #2
        beq p4_pose_selected
        ldb 4,u
        tst 5,u
        beq p4_turn_pose
        ldb 5,u
        andb #3
        bne p4_pose_selected
        inca
        cmpa #12
        blo p4_pose_selected
        clra
        bra p4_pose_selected
p4_turn_pose
        ldy #p4_heading_pose
        cmpa b,y
        beq p4_pose_selected
        jsr p4_pose_step
p4_pose_selected
        sta 11,u
        ldy #p4_pose_codes
        lda a,y
        ora p4_candidate+2
        sta 2,x
        leax -3,x
        stx p4_slot_ptr
        inc p4_slots
        bra p4_project_next
p4_full
        ; Overflow calls $1885: actor state E0, timer at offset13 =32.
        lda #$e0
        sta 10,u
        lda #$32
        sta 13,u
        inc p4_overflow
        bra p4_projection_done
p4_project_next
        leau 16,u
        dec p4_index
        lbne p4_project_actor
p4_projection_done
        clr p4_render_load
        tst hud_mode
        bne p4_projection_ready
        lda p4_slots
        sta p4_render_load
p4_projection_ready
        rts
p4_radar
        lda #$bb
        sta marker_color
        ldy #p4_rivals
        lda p4_params
        sta p4_i
p4_radar_actor
        lda 8,y
        cmpa #12
        blo p4_radar_direct
        lda 4,y
        lsla
        ldx #directions
        ldd a,x
        exg a,b              ; directions stores dx,dy, radar consumes y,x
        adda 7,y
        addb 6,y
        bra p4_radar_center
p4_radar_direct
        lda 7,y
        ldb 6,y
p4_radar_center
        lsla
        adda radar_base_y
        addb radar_base_x
        std ,u++
        sta map_line
        lsra
        lsra
        lsra
        lsra
        lsra
        adda page
        sta MMU+2
        inca
        sta MMU+3
        lda map_line
        anda #$1f
        ora #$40
        addd bias
        tfr d,x
        lda ,x
        ldb 256,x
        std ,u++
        lda #$bb
        sta ,x
        sta 256,x
        leay 16,y
        dec p4_i
        bne p4_radar_actor
        rts

; Snapshot: 256 gameplay bytes plus 330 mutable metadata bytes per side.
p4_side_address
        ldx #$0500
        tst p4_player
        beq p4_side_done
        ldx #$0800
p4_side_done
        rts
p4_save
        jsr p4_side_address
        ldy #$0300
        ldu #256
p4_save_bytes
        lda ,y+
        sta ,x+
        leau -1,u
        cmpu #0
        bne p4_save_bytes
        ldy #flag_table
        ldu #330
p4_save_flags
        lda ,y+
        sta ,x+
        leau -1,u
        cmpu #0
        bne p4_save_flags
        rts
p4_restore
        inc p4_busy
        ldd p4_player
        pshs d
        jsr p4_side_address
        ldy #$0300
        ldu #256
p4_restore_bytes
        lda ,x+
        sta ,y+
        leau -1,u
        cmpu #0
        bne p4_restore_bytes
        ldy #flag_table
        ldu #330
p4_restore_flags
        lda ,x+
        sta ,y+
        leau -1,u
        cmpu #0
        bne p4_restore_flags
        puls d
        std p4_player
        ; Rebuild map; install only remaining objects without reseeding.
        jsr p4_decode
        jsr p4_install
        ; install initializes flag kinds; restore exact remaining list.
        jsr p4_side_address
        leax $60,x
        ldy #game_flags
        ldb #10
p4_restore_remaining
        lda ,x+
        sta ,y+
        decb
        bne p4_restore_remaining
        ; Erase collected objects from the freshly decoded tile map.
        clr p4_count
p4_remove_old
        ldb p4_count
        ldx #game_flags
        tst b,x
        bne p4_remove_next
        lslb
        ldx #p4_positions
        ldd b,x
        std p4_x
        ldy #p4_object_tiles
        jsr p4_put_object
p4_remove_next
        inc p4_count
        lda p4_count
        cmpa #10
        blo p4_remove_old
        lda #1
        sta p4_resume
        jsr game_life
        inc game_cold
        rts
p4_start
        tst p4_started
        bne p4_start_done
        ; Direct matrix reads: 1 = row4/column1; 2 = row4/column2.
        lda #$fd
        sta $ff02
        lda $ff00
        bita #16
        bne p4_start_two
        lda pressed
        ora #16
        sta pressed
p4_start_two
        lda #$fb
        sta $ff02
        lda $ff00
        bita #16
        bne p4_start_one
        lda #2
        sta p4_players
        jsr p4_save
        lda #1
        sta p4_player
        jsr awards_reset
        lda #1
        sta round_no
        ldd #$1357
        std p4_seed
        jsr p4_round
        jsr game_life
        jsr p4_save
        clr p4_player
        jsr p4_restore
        lda pressed
        ora #16
        sta pressed
p4_start_one
        lda pressed
        bita #16
        beq p4_start_done
        inc p4_started
p4_start_done
        lda #$ff
        sta $ff02
        rts
p4_loss
        tst p4_challenge
        beq p4_loss_keep
        jsr p4_round
        jsr awards_life
p4_loss_keep
        lda p4_players
        cmpa #2
        bne p4_loss_single
        jsr p4_save
        lda p4_player
        eora #1
        sta p4_player
        jsr p4_side_address
        tst 6,x
        bne p4_loss_restore
        lda p4_player
        eora #1
        sta p4_player
        tst lives
        lbeq game_lost
p4_loss_restore
        jmp p4_restore
p4_loss_single
        tst lives
        lbeq game_lost
        jsr game_life
        inc game_cold
        rts
p4_spawn_x
        fcb 13,15,17,19,11,15,17
p4_player_pose equ $03c7
p4_heading_pose
        fcb 0,3,6,9
; Exact $253A ring, rotated into display coordinates by asset extraction.
p4_pose_codes
        fcb 0,4,5,1,6,7,2,8,9,3,10,11
; A=current ring index, B=cardinal heading. Step along shortest ring arc.
p4_pose_step
        pshs a
        stb p4_k
        lslb
        addb p4_k
        subb ,s
        beq p4_pose_done
        bpl p4_pose_distance
        addb #12
p4_pose_distance
        cmpb #6
        bhs p4_pose_backward
        inca
        cmpa #12
        blo p4_pose_done
        clra
        bra p4_pose_done
p4_pose_backward
        deca
        bpl p4_pose_done
        lda #11
p4_pose_done
        leas 1,s
        rts
p4_anchors
        fcb 15,0,15,50
p4_object_tiles
        includebin "phase4_objects.bin"
p4_round_table
        includebin "phase4_rounds.bin"
p4_speed_table
        includebin "phase4_speeds.bin"

        include "phase4_rival.inc"

