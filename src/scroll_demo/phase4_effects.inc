; Page 59 holds thirteen 304-byte effect saves for each alternating video buffer.
; No effect data overlaps HUD/text/car saves in pages 62/63.
p4_fx_left equ $03e3
p4_fx_top equ $03e5
p4_fx_width equ $03e7
p4_fx_height equ $03e8
p4_fx_skip equ $03e9
p4_fx_rows equ $03ea
p4_fx_end equ $03eb
p4_fx_start equ $03ed

p4_effect_owner
        lda #59
        sta MMU+4
        ldu #$8000
        lda MMU+5
        bita #1
        beq p4_effect_owner_done
        leau $1000,u
p4_effect_owner_done
        stu p4_fx_start
        rts

p4_fx_slot equ $03ef
p4_fx_want equ $03f0
p4_fx_worldx equ $03f1
p4_fx_worldy equ $03f3
p4_fx_record equ $03f5
p4_fx_drawn equ $03f7
p4_fx_odd equ $03f8
p4_fx_words equ $03f9

; Derive an immutable world-space key. Timers do not invalidate the cache.
p4_prepare_effect
        clr p4_fx_want
        lda p4_fx_slot
        cmpa #cloud_slots
        beq p4_prepare_crash
        ldb #3
        mul
        ldx #game_clouds
        leax d,x
        tst ,x
        beq p4_prepare_done
        lda 1,x
        ldb #24
        mul
        std p4_fx_worldx
        lda 2,x
        ldb #24
        mul
        std p4_fx_worldy
        ; Expire untouched terrain when it scrolls out of the window.
        tst game_state
        beq p4_cloud_in_window
        lda ,x
        cmpa #$ff
        beq p4_cloud_in_window
        ldd p4_fx_worldx
        subd view_x
        addd #39
        cmpd #279
        bhs p4_cloud_evict
        ldd p4_fx_worldy
        subd view_y
        addd #39
        cmpd #279
        blo p4_cloud_in_window
p4_cloud_evict
        clr ,x
        rts
p4_cloud_in_window
        ldy #cloud_tile
        bra p4_prepare_project
p4_prepare_crash
        lda game_state
        cmpa #2
        bne p4_prepare_done
        ldd world_x
        subd #4
        std p4_fx_worldx
        ldd world_y
        subd #4
        std p4_fx_worldy
        ldy #impact_tile
p4_prepare_project
        ldd p4_fx_worldx
        subd view_x
        asra
        rorb
        std p4_fx_left
        ldd p4_fx_worldy
        subd view_y
        std p4_fx_top
        inc p4_fx_want
p4_prepare_done
        rts

; Every live slot is serviced on each owner visit. Deferring a clipped
; restore or redraw can starve the last cloud and retain stale HUD pixels.
; World-anchored effects stay in the terrain ring. Redraw only on a new
; effect, a clip change, or a change of the physical mirrored ring copy.
p4_draw_effects
        ldx #game_clouds
p4_fx_scan
        tst ,x
        bne p4_draw_effects_go
        leax 3,x
        cmpx #cloud_end
        blo p4_fx_scan
        lda game_state
        cmpa #2
        beq p4_draw_effects_go
        rts
p4_draw_effects_go
        jsr p4_effect_owner
        clr p4_fx_slot
p4_effect_draw_loop
        stu p4_fx_record
        jsr p4_prepare_effect
        tst p4_fx_want
        beq p4_effect_draw_next
        jsr p4_plot_effect
p4_effect_draw_next
        ldu p4_fx_record
        leau 304,u
        inc p4_fx_slot
        lda p4_fx_slot
        cmpa #cloud_slots+1
        blo p4_effect_draw_loop
        rts

; Clip signed screen coordinates to the 224x225 road aperture. Source always
; advances by 12 bytes per scanline, including the parts outside the aperture.
p4_plot_effect
        lda #12
        sta p4_fx_width
        lda #24
        sta p4_fx_height
        ldd p4_fx_top
        cmpd #225
        lbge p4_fx_hidden
        cmpd #-23
        lblt p4_fx_hidden
        tsta
        bpl p4_fx_top_ready
        negb
        stb p4_fx_skip
        lda p4_fx_height
        suba p4_fx_skip
        sta p4_fx_height
        lda #12
        mul
        leay d,y
        clra
        clrb
        std p4_fx_top
p4_fx_top_ready
        ldd #225
        subd p4_fx_top
        cmpb p4_fx_height
        bhs p4_fx_bottom_ready
        stb p4_fx_height
p4_fx_bottom_ready
        ldd p4_fx_left
        tst hud_mode
        beq p4_fx_light_limit
        cmpd #112
        bra p4_fx_limit_ready
p4_fx_light_limit
        cmpd #160
p4_fx_limit_ready
        lbge p4_fx_hidden
        cmpd #-11
        lblt p4_fx_hidden
        tsta
        bpl p4_fx_left_ready
        negb
        leay b,y
        lda #12
        pshs b
        suba ,s+
        sta p4_fx_width
        clra
        clrb
        std p4_fx_left
p4_fx_left_ready
        ldd #112
        tst hud_mode
        bne p4_fx_right_limit
        ldd #160
p4_fx_right_limit
        subd p4_fx_left
        cmpb p4_fx_width
        bhs p4_fx_right_ready
        stb p4_fx_width
p4_fx_right_ready
        leax 304,u
        stx p4_fx_end
        lda p4_fx_top+1
        adda base_y
        ldb p4_fx_left+1
        addb base_x
        std ,u
        jsr map_row
        tst 292,u
        beq p4_fx_new_record
        cmpx 294,u
        bne p4_fx_remap
        lda MMU+2
        cmpa 293,u
        bne p4_fx_remap
        ldd 2,u
        cmpa p4_fx_width
        bne p4_fx_remap
        cmpb p4_fx_height
        lbeq p4_fx_hidden
p4_fx_remap
        ; Restore uses width/row scratch. Keep the NEW clipped shape intact.
        pshs x,y
        ldd p4_fx_width
        pshs d
        lda MMU+2
        pshs a
        jsr p4_restore_record
        puls a
        sta MMU+2
        inca
        sta MMU+3
        puls d
        std p4_fx_width
        puls x,y
        bra p4_fx_new_record
p4_fx_new_record
        lda #1
        sta 292,u
        lda parity
        inca
        ora p4_fx_drawn
        sta p4_fx_drawn
        lda MMU+2
        sta 293,u
        stx 294,u
        ldd p4_fx_worldx
        std 296,u
        ldd p4_fx_worldy
        std 298,u
        leau 2,u
        lda p4_fx_width
        ldb p4_fx_height
        std ,u++
        stb p4_fx_rows
        cmpa #12
        bne p4_fx_clipped_row
p4_fx_full_row
        ldd ,x
        std ,u
        ldd 2,x
        std 2,u
        ldd 4,x
        std 4,u
        ldd 6,x
        std 6,u
        ldd 8,x
        std 8,u
        ldd 10,x
        std 10,u
        ldd ,y
        std ,x
        ldd 2,y
        std 2,x
        ldd 4,y
        std 4,x
        ldd 6,y
        std 6,x
        ldd 8,y
        std 8,x
        ldd 10,y
        std 10,x
        leau 12,u
        leay 12,y
        leax 256,x
        dec p4_fx_rows
        bne p4_fx_full_row
        ldu p4_fx_end
        rts
p4_fx_clipped_row
        lda p4_fx_width
        lsra
        lsla
        ldu #p4_fx_clip_table
        ldu a,u
        stu p4_fx_words
        lda p4_fx_width
        anda #1
        sta p4_fx_odd
        ldu p4_fx_record
        leau 4,u
p4_fx_clipped_next_row
        jmp [p4_fx_words]
p4_fx_clip_table
        fdb p4_fx_clip_0,p4_fx_clip_1,p4_fx_clip_2,p4_fx_clip_3,p4_fx_clip_4,p4_fx_clip_5
p4_fx_clip_5
        ldd 8,x
        std 8,u
        ldd 8,y
        std 8,x
p4_fx_clip_4
        ldd 6,x
        std 6,u
        ldd 6,y
        std 6,x
p4_fx_clip_3
        ldd 4,x
        std 4,u
        ldd 4,y
        std 4,x
p4_fx_clip_2
        ldd 2,x
        std 2,u
        ldd 2,y
        std 2,x
p4_fx_clip_1
        ldd ,x
        std ,u
        ldd ,y
        std ,x
p4_fx_clip_0
        ldb p4_fx_width
        andb #$fe
        leau b,u
        leay b,y
        leax b,x
        tst p4_fx_odd
        beq p4_fx_clipped_advance
        lda ,x
        sta ,u+
        lda ,y+
        sta ,x+
p4_fx_clipped_advance
        clra
        ldb #12
        subb p4_fx_width
        leay d,y
        ldd #256
        subb p4_fx_width
        sbca #0
        leax d,x
        dec p4_fx_rows
        bne p4_fx_clipped_next_row
        ldu p4_fx_end
p4_fx_hidden
        rts

p4_undo_effects
        lda parity
        inca
        bita p4_fx_drawn
        bne p4_undo_scan
        rts
p4_undo_scan
        coma
        anda p4_fx_drawn
        sta p4_fx_drawn
        jsr p4_effect_owner
        leau cloud_slots*304,u
        lda #cloud_slots
        sta p4_fx_slot
p4_undo_next
        stu p4_fx_record
        tst 292,u
        beq p4_undo_keep
        ldx owner
        lda old_mode,x
        cmpa hud_mode
        bne p4_undo_changed
        jsr p4_prepare_effect
        tst p4_fx_want
        beq p4_undo_clipped_check
        ldd p4_fx_worldx
        cmpd 296,u
        bne p4_undo_changed
        ldd p4_fx_worldy
        cmpd 298,u
        bne p4_undo_changed
        ldd 2,u
        cmpd #12*256+24
        bne p4_undo_clipped_check
        ldd p4_fx_left
        cmpd #100
        bhi p4_undo_clipped_check
        ldd p4_fx_top
        cmpd #201
        bls p4_undo_keep
p4_undo_clipped_check
p4_undo_changed
        jsr p4_restore_record
p4_undo_keep
        ldu p4_fx_record
        tst 292,u
        beq p4_undo_slot_next
        lda parity
        inca
        ora p4_fx_drawn
        sta p4_fx_drawn
p4_undo_slot_next
        leau -304,u
        dec p4_fx_slot
        bpl p4_undo_next
        rts

p4_restore_record
        pshs u
        clr 292,u
        lda 293,u
        sta MMU+2
        inca
        sta MMU+3
        ldx 294,u
        ldd 2,u
        leau 4,u
        sta p4_fx_width
        stb p4_fx_rows
        cmpa #12
        bne p4_undo_clipped_row
p4_undo_full_row
        ldd ,u
        std ,x
        ldd 2,u
        std 2,x
        ldd 4,u
        std 4,x
        ldd 6,u
        std 6,x
        ldd 8,u
        std 8,x
        ldd 10,u
        std 10,x
        leau 12,u
        leax 256,x
        dec p4_fx_rows
        bne p4_undo_full_row
        bra p4_undo_record_done
p4_undo_clipped_row
        lda p4_fx_width
        lsra
        lsla
        ldy #p4_undo_clip_table
        ldy a,y
        sty p4_fx_words
        lda p4_fx_width
        anda #1
        sta p4_fx_odd
p4_undo_clipped_next_row
        jmp [p4_fx_words]
p4_undo_clip_table
        fdb p4_undo_clip_0,p4_undo_clip_1,p4_undo_clip_2,p4_undo_clip_3,p4_undo_clip_4,p4_undo_clip_5
p4_undo_clip_5
        ldd 8,u
        std 8,x
p4_undo_clip_4
        ldd 6,u
        std 6,x
p4_undo_clip_3
        ldd 4,u
        std 4,x
p4_undo_clip_2
        ldd 2,u
        std 2,x
p4_undo_clip_1
        ldd ,u
        std ,x
p4_undo_clip_0
        ldb p4_fx_width
        andb #$fe
        leau b,u
        leax b,x
        tst p4_fx_odd
        beq p4_undo_clipped_advance
        lda ,u+
        sta ,x+
p4_undo_clipped_advance
        ldd #256
        subb p4_fx_width
        sbca #0
        leax d,x
        dec p4_fx_rows
        bne p4_undo_clipped_next_row
p4_undo_record_done
        puls u,pc
