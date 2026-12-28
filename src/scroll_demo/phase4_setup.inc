; Phase 4 resident setup. No calls from the active driving path.
; Low-RAM ownership: $0500..$0aff snapshots, $1100..$1249 flag metadata,
; $1400..$146f rivals, $1800..$1eff setup occupancy; stack $1f00..$1fff.
        include "phase4_hud_state.inc"
p4_busy equ $0140
p4_maze equ $0380
p4_difficulty equ $0381
p4_params equ $0382
p4_challenge equ $038a
p4_player equ $038b
p4_players equ $038c
p4_seed equ $038d
p4_tier_time equ $038f
p4_tier equ $0391
p4_rspeed equ $0392
p4_rocks equ $0394
p4_positions equ $03ac
p4_resume equ $03c0
p4_started equ $03c1
p4_hit equ $03c2
p4_index equ $03c3
p4_slots equ $03c4
p4_overflow equ $03c5
p4_knocks equ $03c6
        ifndef PHASE4_DISK
p4_rom_busy equ $03c8
        endc
p4_slot_ptr equ $03c9
p4_last_nearest equ $0160
p4_render_load equ $bf
p4_x equ $03d0
p4_y equ $03d1
p4_ty equ $03d2
p4_desc equ $03d3
p4_graph equ $03d4
p4_i equ $03d5
p4_j equ $03d6
p4_k equ $03d7
p4_candidate equ $03d8
p4_limit equ $03e1
p4_count equ $03db
p4_ptr equ $03dc
p4_row equ $03de
p4_align equ $03df
p4_parity equ $03e0
p4_rivals equ $1400

p4_decode
        lda #3
        tfr a,dp
        setdp $03
        lda round_no
        deca
        lsra
        lsra
        anda #3
        sta <p4_maze
        ldb #0
        ldx #p4_maps
        leax d,x
        ldu #$1800
p4_unpack
        lda ,x+
        ldb #8
p4_unpack_bit
        lsla
        pshs a
        lda #0
        rola
        sta ,u+
        puls a
        decb
        bne p4_unpack_bit
        cmpu #$1f00
        blo p4_unpack
        ; Clear all map margins before painting all 1,792 logical cells.
        ifdef PHASE4_DISK
        lda #DISK_TILE_FIRST
        else
        lda #48
        endc
p4_clear_page
        sta MMU+2
        ldx #$4000
p4_clear_map
        clr ,x+
        cmpx #$6000
        blo p4_clear_map
        inca
        ifdef PHASE4_DISK
        cmpa #DISK_TILE_SECOND+1
        else
        cmpa #51
        endc
        blo p4_clear_page
        lda #51
        sta MMU+3
        clr <p4_y
p4_build_row
        clr <p4_x
p4_build_cell
        clr <p4_desc
        clr <p4_graph
        lda <p4_x
        ldb <p4_y
        lbsr p4_wall
        tsta
        beq p4_build_road
        ldy #p4_neighbors
        ldb #9
p4_descriptor
        pshs b,y
        lda ,y
        adda <p4_x
        ldb 1,y
        addb <p4_y
        cmpa #32
        bhs p4_neighbor_next
        cmpb #56
        bhs p4_neighbor_next
        bsr p4_wall
        tsta
        beq p4_neighbor_next
        lda <p4_desc
        ora 2,y
        sta <p4_desc
p4_neighbor_next
        puls b,y
        leay 3,y
        decb
        bne p4_descriptor
        lda <p4_desc
        bne p4_recipe
        lda #$87
        bra p4_recipe
p4_build_road
        ldy #p4_exits
        ldb #4
p4_exit_loop
        pshs b,y
        lda ,y
        adda <p4_x
        ldb 1,y
        addb <p4_y
        bsr p4_wall
        tsta
        bne p4_exit_next
        lda <p4_graph
        ora 2,y
        sta <p4_graph
p4_exit_next
        puls b,y
        leay 3,y
        decb
        bne p4_exit_loop
        clra
p4_recipe
        ldb #2
        mul
        ldx #p4_lookup
        ldd d,x
        ldy #p4_recipes
        leay d,y
        bsr p4_put
        lda <p4_y
        ldb #32
        mul
        addb <p4_x
        adca #$79
        tfr d,x
        lda <p4_graph
        sta ,x
        inc <p4_x
        lda <p4_x
        cmpa #32
        lblo p4_build_cell
        inc <p4_y
        lda <p4_y
        cmpa #56
        lblo p4_build_row
        clra
        tfr a,dp
        setdp $00
        rts

; Return occupancy A; outside the maze is closed for navigation.
p4_wall
        cmpa #32
        bhs p4_closed
        cmpb #56
        bhs p4_closed
        pshs x,a
        tfr b,a
        ldb #32
        mul
        addb ,s+
        adca #$18
        tfr d,x
        lda ,x
        puls x,pc
p4_closed
        lda #1
        rts

; Paint 3x3 tile IDs at p4_x,p4_y; Y points to nine tile IDs.
; The decoder already has DP=$03. Object installation runs with DP=$00.
p4_put_object
        pshs dp
        lda #3
        tfr a,dp
        bsr p4_put
        puls dp,pc
        setdp $03
p4_put
        ifdef PHASE4_DISK
        lda <p4_x
        cmpa #32
        bhs p4_put_done
        lda <p4_y
        cmpa #56
        bhs p4_put_done
        endc
        lda <p4_y
        ldb #3
        mul
        stb <p4_ty
        lda #3
        sta <p4_j
p4_put_row
        ifdef PHASE4_DISK
        lda <p4_x
        ldb #3
        mul
        lda <p4_ty
        jsr disk_tile_address
        else
        lda <p4_ty
        lsra
        lsra
        lsra
        lsra
        lsra
        lsra
        adda #48
        sta MMU+2
        ldb <p4_ty
        andb #63
        lda #128
        mul
        addd #$4000
        pshs d
        lda <p4_x
        ldb #3
        mul
        addd ,s++
        tfr d,x
        endc
        ldd ,y++
        std ,x
        lda ,y+
        sta 2,x
        inc <p4_ty
        dec <p4_j
        bne p4_put_row
        ifdef PHASE4_DISK
p4_put_done
        endc
        setdp $00
        rts

p4_neighbors
        fcb 255,255,$80,0,255,$40,1,255,$04
        fcb 255,0,$08,0,0,0,1,0,$20
        fcb 255,1,$01,0,1,$10,1,1,$02
p4_exits
        fcb 1,0,2,0,1,8,255,0,1,0,255,4
p4_maps
        includebin "phase4_maps.bin"
p4_lookup
        includebin "phase4_lookup.bin"
p4_recipes
        includebin "phase4_recipes.bin"
