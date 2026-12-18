; Radar and temporary road effects have separate owner-local save stacks.
; The car and marker passes restore in reverse painter order.
game_project
        ldd rival_x
        bsr coordinate
        sta dot_cells+4
        ldd rival_y
        bsr coordinate
        sta dot_cells+3
        lda rival_dir
        tst rival_stun
        beq game_pose
        lda rival_stun
        lsra
        lsra
        anda #3
game_pose
        sta car_state+5
        ldd rival_y
        subd view_y
        cmpd #208
        bhi rival_hidden
        stb car_state+3
        ldd rival_x
        subd view_x
        pshs d
        lda heading
        cmpa rival_dir
        bne raw_rival
        bita #1
        bne raw_rival
        ldd world_x
        subd view_x
        subb car_state+1
        negb
        addb 1,s
        stb 1,s
raw_rival
        puls d
        cmpd #208
        bhi rival_hidden
        stb car_state+4
        bra show_player
rival_hidden
        lda #255
        sta car_state+3
show_player
        lda game_state
        cmpa #2
        beq hide_player
        cmpa #4
        bne project_bar
hide_player
        lda #255
        sta car_state
project_bar
        ; ceil(22 * coarse / 60), with a visible last sliver until empty.
        lda fuel
        ldb #94
        mul
        tstb
        beq bar_exact
        inca
bar_exact
        nega
        adda #22
        bpl bar_save
        clra
bar_save
        sta fuel_offset
        rts
coordinate
        addd #8
        lsra
        rorb
        lsra
        rorb
        lsra
        rorb
        lda #171
        mul
        lsra
        rts

game_radar
        ldy #flag_table
        ldu #$b996
        ldx #game_flags
radar_flags
        lda ,x+
        beq flag_skip
        cmpa #2
        bne flag_lit
        lda sim_field
        bita #16
        bne flag_skip
flag_lit
        pshs x
        lda #$33
        sta marker_color
        lda 1,y
        ldb ,y
        jsr plot_marker
        puls x
flag_skip
        leay 33,y
        cmpx #game_flags+10
        blo radar_flags
        lda #$bb
        sta marker_color
        ldd dot_cells+3
        jsr plot_marker
        lda #$11
        ldb sim_field
        bitb #8
        beq player_lit
        clra
player_lit
        sta marker_color
        ldd dot_cells
        adda #29
        addb #15
        jsr plot_marker
        stu $b00c
        ldu #$b300
        ldy #game_clouds
draw_clouds
        tst ,y
        beq cloud_hidden
        lda 2,y
        ldb #24
        mul
        addd #8
        subd view_y
        cmpd #216
        bhi cloud_hidden
        stb fx_y
        lda 1,y
        ldb #24
        mul
        addd #8
        subd view_x
        cmpd #216
        bhi cloud_hidden
        lsrb
        lda fx_y
        pshs y
        ldy #cloud_tile
        jsr plot_effect
        puls y
cloud_hidden
        leay 3,y
        cmpy #game_clouds+9
        blo draw_clouds
        lda game_state
        cmpa #2
        bne effects_done
        ldd world_y
        subd view_y
        addb #4
        tfr b,a
        ldb car_state+1
        lsrb
        addb #2
        ldy #impact_tile
        bsr plot_effect
effects_done
        stu $b00e
        rts
marker_color equ $036d
fx_y equ $036e
plot_marker
        lsla
        adda #hud_radar_y
        addb #hud_radar_x
        adda base_y
        addb base_x
        std ,u++
        jsr map_row
        lda ,x
        ldb 256,x
        std ,u++
        lda marker_color
        sta ,x
        sta 256,x
        rts

plot_effect
        adda base_y
        addb base_x
        std ,u++
        jsr map_row
        lda #8
        sta fx_y
effect_row
        ldd ,x
        std ,u++
        ldd 2,x
        std ,u++
        ldd ,y++
        std ,x
        ldd ,y++
        std 2,x
        leax 256,x
        dec fx_y
        bne effect_row
        rts

game_undo
        ldu $b00e
undo_fx
        cmpu #$b300
        beq undo_dots
        leau -34,u
        ldd ,u
        jsr map_row
        leay 2,u
        lda #8
        sta fx_y
undo_row
        ldd ,y++
        std ,x
        ldd ,y++
        std 2,x
        leax 256,x
        dec fx_y
        bne undo_row
        bra undo_fx
undo_dots
        ldu $b00c
undo_dot
        leau -4,u
        ldd ,u
        jsr map_row
        ldd 2,u
        sta ,x
        stb 256,x
        cmpu #$b996
        bhi undo_dot
        rts
cloud_tile
        includebin "cloud.bin"
impact_tile
        includebin "impact.bin"
