; Full-map driver. World coordinates are unsigned sprite top-left pixels.
world_x equ $31
world_y equ $33
view_x  equ $35
view_y  equ $37
cell_x  equ $39
cell_y  equ $3a
heading equ $3b
progress equ $3c
steps   equ $3d
choices equ $3e
surface equ $3f
dot_cells equ $54
target_x equ $68
target_y equ $69
align_x equ $6a
cache_page equ $6b
tx equ $6c
ty equ $6d
count equ $6e
refilled equ $73
step_mode equ $74
t_held equ $75
saved_page equ 5
player_moved equ $b1
parallel_dy equ $b2
parallel_dx equ $b3
keep_hud equ $b4
map_line equ $b5
key_column_four equ $b6
hud_page equ $b7
saved_view equ 8

maze_start
        ldx #$b000
        stx owner
        lda #62
init_surface
        sta MMU+5
        clr valid,x
        clr saved_page,x
        clr saved_bias,x
        clr saved_bias+1,x
        inca
        cmpa #64
        blo init_surface
        ifdef ROUND1
        jsr player_reset
        else
        ldd #16*256+30
        std cell_x
        ldd #16*24+4
        std world_x
        ldd #30*24+4
        std world_y
        inc manual
        ifdef PICKUP
        jsr pickup_setup
        endc
        endc
        jmp update_cars

; Advance one pixel at a time, testing exits at every cell centre. A held
; perpendicular input continues straight until a matching exit opens.
drive_player
        lda keys
        anda #15
        ifdef ROUND1
        bne store_request
        lda request
store_request
        endc
        sta request
        bne drive_active
        tst manual
        bne drive_stop
drive_active
        tst step_mode
        beq real_time
        lda elapsed
        cmpa #1
        bne drive_stop
        lda #2
        bra step_count
real_time
        lda player_fraction
        ifdef ROUND1
        adda game_speed+1
        sta player_fraction
        lda game_speed
        else
        adda #$20
        sta player_fraction
        lda #2
        endc
        adca #0
        ifdef ROUND1
        beq drive_stop
        endc
step_count
        sta steps
        lda #51
        sta MMU+6
drive_pixel
        tst progress
        beq junction
        lda heading
        eora #2
        ldx #direction_bits
        ldb a,x
        bitb request
        beq advance
        sta heading
        lda #24
        suba progress
        sta progress
        lda heading
        bsr move_cell
        bra advance
drive_stop
        rts
junction
        lda cell_y
        ldb #32
        mul
        addb cell_x
        ldx #$d900
        lda d,x
        sta choices
        anda request
        bne choose_exit
        ldx #direction_bits
        ldb heading
        lda b,x
        bita choices
        bne advance
        tst manual
        bne drive_stop
        ; Automatic mode turns clockwise until it finds a road.
auto_exit
        incb
        andb #3
        lda b,x
        bita choices
        beq auto_exit
        stb heading
        bra advance
choose_exit
        ldx #direction_bits
        clrb
try_exit
        bita b,x
        bne chosen
        incb
        bra try_exit
chosen
        stb heading
advance
        inc player_moved
        ldb heading
        ldx #world_x
        bsr apply_delta
        inc progress
        lda progress
        cmpa #24
        bne next_step
        clr progress
        lda heading
        eora #2
        bsr move_cell
next_step
        dec steps
        lbne drive_pixel
        rts
; Move the segment origin one cell opposite A (used on reversal and arrival).
move_cell
        eora #2
        ldx #cell_x
        bita #1
        beq cell_axis
        leax 1,x
cell_axis
        bita #2
        bne cell_minus
        inc ,x
        rts
cell_minus
        dec ,x
        rts
apply_delta
        bitb #1
        beq pixel_axis
        leax 2,x
pixel_axis
        bitb #2
        bne pixel_minus
        ldd ,x
        addd #1
        std ,x
        rts
pixel_minus
        ldd ,x
        subd #1
        std ,x
        rts

; Clamp the camera against the 224 x 224 playfield. The extra 96 pixels
; behind the transparent HUD are padded to black beyond the east edge.
project_cars
        ldd world_x
        subd #104
        bcc x_positive
        clra
        clrb
x_positive
        cmpd #544
        bls x_clamped
        ldd #544
x_clamped
        andb #$fe
        std view_x
        ldd world_y
        subd #104
        bcc y_positive
        clra
        clrb
y_positive
        cmpd #1120
        bls y_clamped
        ldd #1120
y_clamped
        std view_y
        ldd world_x
        ; Keep the sprite centred while the camera follows in two-pixel
        ; steps. Only the screen coordinate loses the odd world pixel.
        cmpd #104
        blo player_at_edge
        cmpd #648
        bhi player_at_edge
        ldb #104
        bra player_screen_x
player_at_edge
        subd view_x
player_screen_x
        stb car_state+1
        ldd world_y
        subd view_y
        stb car_state
        lda heading
        sta car_state+2
        ldb cell_y
        subb #29
        stb dot_cells
        ldb cell_x
        subb #15
        stb dot_cells+1
        lda progress
        cmpa #12
        blo rivals
        lda heading
        eora #2
        ldx #dot_cells+1
        bita #1
        beq dot_axis
        leax -1,x
dot_axis
        bita #2
        beq dot_minus
        inc ,x
        bra rivals
dot_minus
        dec ,x
rivals
        ifdef ROUND1
        jmp game_project
        else
        ifdef CAPACITY
        jmp capacity_cars
        else
        ; Equal-speed cars share the player's screen anchor. Round the
        ; fractional distance once, then convert it to a signed axis delta.
        ldd #0
        std parallel_dy
        tst player_moved
        beq rivals_ready
        tst step_mode
        bne rivals_ready
        ldb fraction
        addd #128
        subb player_fraction
        sbca #0
        ldb heading
        bitb #2
        beq parallel_axis
        nega
parallel_axis
        bitb #1
        beq parallel_x
        sta parallel_dy
        bra rivals_ready
parallel_x
        ; Includes the odd pixel discarded by the two-pixel camera.
        adda car_state+1
        adda view_x+1
        suba world_x+1
        sta parallel_dx
rivals_ready
        ldx #car_state+3
        ldu #dot_cells+3
        ldy #radar_cells+128
project_rival
        ldd ,x
        eora #$80
        eorb #$80
        lda a,y
        ldb b,y
        std ,u
        ; Radar above uses the original route. The cropped loop has at
        ; least 28 pixels of margin for this display-only adjustment.
        lda 2,x
        cmpa heading
        bne project_raw
        ldd ,x
        adda parallel_dy
        addb parallel_dx
        std ,x
project_raw
        clra
        ldb ,x
        addd #29*24
        subd view_y
        cmpd #208
        bhi offscreen
        stb ,x
        clra
        ldb 1,x
        addd #15*24
        subd view_x
        cmpd #208
        bhi offscreen
        stb 1,x
        bra next_rival
offscreen
        lda #255
        sta ,x
next_rival
        ifndef PICKUP
        leax 3,x
        leau 3,u
        cmpx #car_state+18
        blo project_rival
        endc
        rts
        endc

        endc
; Two 24-page terrain rings. Alternating views are 256 lines apart.
; Every 512 lines the scanout continues into a mirrored tail.
parity   equ $76
bias     equ $77
voff_bias equ $79
ring_y   equ $7a
slot     equ $7b
left_edge equ $7c
span_len equ $7e
physical equ $7f
rows_left equ $8c
saved_bias equ 6
history equ $80

choose_surface
        lda parity
        eora #1
        sta parity
        adda #62
        sta MMU+5
        ldx owner
        lda saved_page,x
        sta page
        ldd saved_bias,x
        std bias
        lda view_x+1
        anda #2
        adda parity
        sta surface
        ldd view_x
        lsra
        rorb
        lsra
        rorb
        lsra
        rorb
        stb target_x
        ldd view_y
        lsra
        rorb
        lsra
        rorb
        lsra
        rorb
        stb target_y
        rts

; Both phase caches advance together. VOFF supplies the 8-byte portion
; of the horizontal displacement, HOFF supplies the 2-byte remainder.
stream_edges
        clr refilled
        ; Prepare a strip even at maximum sprite load. Otherwise a
        ; two-tile crossing can force four full rows into one frame.
        lda #51
        sta MMU+6
        ; Scanout below uses the page and row left by the last update.
        ; Complete the alternate alignment first on every target.
        lda surface
        eora #2
        jsr update_ring
        ifdef PHASE4
        jsr p4_reveal
        endc
        lda surface
        jsr update_ring
        ifdef PHASE4
        jsr p4_reveal
        endc
        lda parity
        adda #62
        sta MMU+5
        lda ring_y
        tfr a,b
        lsra
        lsra
        adda cache_page
        sta page
        andb #3
        lslb
        lslb
        lslb
        stb camera_y
        lda view_y+1
        anda #7
        adda camera_y
        sta camera_y
        ldd view_x
        lsra
        rorb
        andb #$fe
        addd #8
        pshs b
        andb #$f8
        std bias
        lsra
        rorb
        lsra
        rorb
        lsra
        rorb
        stb voff_bias
        puls b
        andb #6
        stb camera_x
        rts

        ifdef PHASE4
 ; Restore only bytes which leave the panel, before masking entering edges.
p4_reveal
        lda #54
        sta MMU+6
        jsr p4_reveal_prepare
        lda #51
        sta MMU+6
        rts

p4_reveal_blit
        lda #58
        sta MMU+6
        jsr $de00
        bra p4_reveal_ret

p4_reveal_col
        lda #51
        sta MMU+6
        jsr paint_column_part
p4_reveal_ret
        lda #54
        sta MMU+6
        rts

        endc

; X points to the previous tile coordinates for this alignment and parity.
update_ring
        sta slot
        anda #2
        lsra
        sta align_x
        ldb #24
        mul
        stb cache_page
        ldb slot
        lda #3
        mul
        ldx #history
        leax b,x
        ; Stagger mirror work. Only one phase enters its tail at a time.
        lda parity
        eora align_x
        beq unshifted
        lda target_y
        adda #32
        bra wrap_y
unshifted
        lda target_y
wrap_y
        anda #63
        sta ring_y
        sta physical
        lda #29
        sta rows_left
        lda target_y
        sta ty
        ; Each history slot owns a direction and prefix length in the
        ; off-screen strip beside its last complete window.
        ldd 16,x
        std prepared
        clr 17,x
        lda 64,x
        sta prior_edge
        clr 64,x
        tst 2,x
        lbeq cold
        ldd target_x
        cmpd ,x
        lbeq keep_prefix
        lda target_x
        suba ,x
        bpl abs_x
        nega
abs_x
        cmpa #41
        lbhs cold
        lda target_y
        suba 1,x
        bpl abs_y
        nega
abs_y
        cmpa #29
        lbhs cold
        tsta
        lbeq horizontal_run
        ldb target_x
        cmpb ,x
        lbeq vertical_run
        ; At a turn, a fully prepared strip already covers the old
        ; window shifted one tile. Only paint the perpendicular edge.
        cmpa #1
        lbne tile_row
        lda prepared+1
        cmpa #29
        bne check_row
        ; A completed column covers the X step of a diagonal turn.
        ; Require the exact adjacent column in the prepared direction.
        lda ,x
        ldb prepared
        beq turn_right
        cmpb #2
        lbne tile_row
        deca
        bra turn_column
turn_right
        inca
turn_column
        cmpa target_x
        lbne tile_row
        sta ,x
        lda #1
        jmp vertical_run
check_row
        cmpa #41
        lbne tile_row
        ldb #1
        lda target_y
        cmpa 1,x
        bhi turn_check
        ldb #3
turn_check
        cmpb prepared
        lbne tile_row
        sta 1,x
        jmp horizontal_run
cold
        inc refilled
        clr 2,x
        lbra entire_row
tile_row
        ifdef PHASE4
        lda target_x
        suba ,x
        bpl p4_diag_dx
        nega
p4_diag_dx
        cmpa #1
        bne p4_tile_row_full
        lda target_y
        suba 1,x
        bpl p4_diag_dy
        nega
p4_diag_dy
        cmpa #1
        bne p4_tile_row_full
        ; 1x1 diagonal corner: paint 1 full row + 1 full column instead of 29 spans.
        clr prefix_len
        lda #41
        sta span_len
        lda target_y
        cmpa 1,x
        blo p4_diag_up
        adda #28
p4_diag_up
        sta strip_pos
        pshs x
        jsr paint_row_part
        puls x
        ; The entering row already painted the corner. Omit that tile
        ; from the column, starting below it on an upward diagonal.
        lda ty
        cmpa target_y
        bne p4_diag_column
        inc prefix_len
p4_diag_column
        lda #28
        sta rows_left
        lda target_x
        cmpa ,x
        blo p4_diag_left
        adda #40
p4_diag_left
        sta strip_pos
        pshs x
        jsr paint_column_part
        puls x
        lbra remember_window
p4_tile_row_full
        endc
        lda target_x
        sta tx
        lda #41
        sta span_len
        lda ty
        suba 1,x
        cmpa #29
        bhs paint_span
        lda target_x
        suba ,x
        beq row_done
        blo new_left
        sta span_len
        lda ,x
        adda #41
        sta tx
        bra paint_span
new_left
        nega
        sta span_len
paint_span
        pshs x
        jsr draw_span
        puls x
row_done
        lda physical
        inca
        anda #63
        sta physical
        inc ty
        dec rows_left
        ifdef PHASE4
        lbne p4_tile_row_full
        else
        lbne tile_row
        endc
        bra remember_window
entire_row
        lda target_x
        sta tx
        lda #41
        sta span_len
        pshs x
vertical_span
        jsr draw_span
        lda physical
        inca
        anda #63
        sta physical
        inc ty
        dec rows_left
        bne vertical_span
        puls x
remember_window
        ldd target_x
        std ,x
        lda #1
        sta 2,x
        rts
keep_prefix
        ; A clamped camera can leave a whole refresh available to
        ; prepare the requested vertical exit before a turn.
        lda request
        bne idle_keys
        tst manual
        bne retain_prefix
        ldy #direction_bits
        ldb heading
        lda b,y
idle_keys
        ; If horizontal movement is blocked, prepare an open vertical
        ; exit. Prefer down when both exits are available.
        tst progress
        bne idle_choice
        bita choices
        bne idle_choice
        bita #3
        beq idle_choice
        lda choices
        anda #12
        beq retain_prefix
idle_choice
        sta idle_request
        anda #12
        beq idle_horizontal
        cmpa #4
        bne idle_down
        lda target_y
        beq retain_prefix
        deca
        ldb #3
        bra idle_row
idle_down
        lda target_y
        cmpa #140
        bhs retain_prefix
        adda #29
        ldb #1
idle_row
        sta strip_pos
        cmpb prepared
        bne idle_prepare
        lda prepared+1
        cmpa #41
        beq retain_prefix
idle_prepare
        ifdef PHASE4
        jsr p4_idle_prefix
        lda #41
        jsr p4_idle_size
        beq retain_prefix
        sta span_len
        pshs x
        jsr paint_row_part
        puls x,pc
        else
        stb 16,x
        lda #41
        sta 17,x
        sta span_len
        clr prefix_len
        pshs x
        jsr paint_row_part
        puls x,pc
        endc
retain_prefix
        lda prepared+1
        sta 17,x
        rts
idle_horizontal
        lda idle_request
        anda #3
        beq retain_prefix
        cmpa #1
        beq idle_left
        lda target_x
        cmpa #68
        bhs retain_prefix
        adda #41
        clrb
        bra idle_column
idle_left
        lda target_x
        beq retain_prefix
        deca
        ldb #2
idle_column
        sta strip_pos
        cmpb prepared
        bne idle_column_start
        lda prepared+1
        cmpa #29
        beq retain_prefix
idle_column_start
        ifdef PHASE4
        jsr p4_idle_prefix
        lda #29
        jsr p4_idle_size
        lbeq retain_prefix
        sta rows_left
        pshs x
        jsr paint_column_part
        puls x,pc
p4_idle_prefix
        stb 16,x
        clra
        cmpb prepared
        bne p4_idle_prefix_done
        lda prepared+1
p4_idle_prefix_done
        sta prefix_len
        rts
p4_idle_size
        suba prefix_len
        cmpa #row_budget
        bls p4_idle_capped
        lda #row_budget
p4_idle_capped
        adda prefix_len
        sta 17,x
        suba prefix_len
        rts
        else
        stb 16,x
        lda #29
        sta 17,x
        sta rows_left
        clr prefix_len
        pshs x
        jsr paint_column_part
        puls x,pc
        endc

prepared equ $a0
strip_pos equ $a2
strip_step equ $a3
remaining equ $a4
prefix_len equ $a5

; Walk strips from the old window towards the requested window. A prefix
; is reusable only along the same axis and in the same direction.
vertical_run
        sta remaining
        ldb #1
        lda 1,x
        cmpa target_y
        blo rows_down
        ldb #3
        deca
        bra rows_ready
rows_down
        adda #29
rows_ready
        sta strip_pos
        ; When reversing immediately, the exiting row from the previous
        ; window is still intact. Discard this hint after any other update.
        cmpb prior_edge
        bne normal_row
        stb prepared
        lda #41
        sta prepared+1
normal_row
        tfr b,a
        eora #2
        sta 64,x
        jsr take_prefix
        pshs x
row_pending
        lda #41
        suba prefix_len
        beq row_consumed
        sta span_len
        jsr paint_row_part
row_consumed
        clr prefix_len
        lda strip_pos
        adda strip_step
        sta strip_pos
        dec remaining
        bne row_pending
        puls x
        ; The car has turned but X still falls inside the same tile.
        ; Spend the remaining strip budget on the new direction.
        lda heading
        bita #1
        bne continue_rows
        tst multi_strip
        lbne remember_window
        ldb heading
        lda target_x
        tstb
        bne prepare_left
        cmpa #68
        lbhs remember_window
        adda #41
        bra start_turn
prepare_left
        tsta
        lbeq remember_window
        deca
start_turn
        sta strip_pos
        stb 16,x
        ifdef PHASE4
        lda #8
        else
        lda prepared+1
        lsra
        adda #row_budget
        cmpa #29
        bls turn_size
        lda #29
        endc
turn_size
        ifndef PHASE4
        tsta
        lbeq remember_window
        endc
        sta 17,x
        sta rows_left
        pshs x
        jsr paint_column_part
        puls x
        lbra remember_window
continue_rows
        ; Leave at most one extra row. Keep a guard against the other
        ; parity when a long frame moves the camera several rows.
        lda strip_pos
        cmpa #169
        lbhs remember_window
        lda slot
        eora #1
        ldb #3
        mul
        ldy #history
        leay b,y
        lda target_y
        suba 1,y
        adda #1
        cmpa #2
        lbhi remember_window
        ifdef PHASE4
        ; A completed row consumes 41-prefix tiles. Advancing the next
        ; prefix by six caps a single-row visit at 47 tiles, instead of
        ; allowing the old prefix-dependent burst of up to 60 tiles.
        ldb #6
        lda #41
        else
        lda #41
        ldb #row_budget
        endc
        jsr plan_prefix
        lbeq remember_window
        sta span_len
        pshs x
        jsr paint_row_part
        puls x
        lbra remember_window

paint_row_part
        lda target_x
        adda prefix_len
        sta tx
        lda strip_pos
        sta ty
        suba target_y
        adda ring_y
        anda #63
        sta physical
        jmp draw_span

multi_strip equ $a6
        ifdef PHASE4
row_budget equ 19
        else
row_budget equ 6
        endc
idle_request equ $a8
prior_edge equ $b0
take_prefix
        lda remaining
        deca
        sta multi_strip
        stb 16,x
        lda #1
        bitb #2
        beq forward_strip
        nega
forward_strip
        sta strip_step
        clr prefix_len
        cmpb prepared
        bne prefix_reset
        lda prepared+1
        sta prefix_len
        rts
prefix_reset
        clr prepared+1
        rts

; A = strip size, B = extra tiles per visit. When two strips enter,
; finish both and restart the advance on the next visit.
plan_prefix
        tst multi_strip
        bne no_extra
        ifdef PHASE4
        pshs a
        lda <p4_render_load
        cmpa #2
        puls a
        bhs no_extra
        endc
        addb prepared+1
        pshs b
        cmpa ,s+
        bls cap_strip
        tfr b,a
cap_strip
        sta 17,x
        rts
no_extra
        clra
        rts

horizontal_run
        ldb #0
        lda ,x
        cmpa target_x
        blo columns_right
        ldb #2
        suba target_x
        sta remaining
        lda ,x
        deca
        bra columns_ready
columns_right
        lda target_x
        suba ,x
        sta remaining
        lda ,x
        adda #41
columns_ready
        sta strip_pos
        jsr take_prefix
        ; A completed column covers the last horizontal step of a turn.
        ; Use this visit for the first row in the new direction, before
        ; this buffer can advance by two vertical tiles on its next use.
        lda prefix_len
        cmpa #29
        bne finish_columns
        tst multi_strip
        bne finish_columns
        ldb heading
        bitb #1
        beq finish_columns
        lda target_x
        sta ,x
        clr prepared+1
        lda target_y
        cmpb #1
        lbeq idle_down
        tsta
        lbeq remember_window
        deca
        lbra idle_row
finish_columns
        pshs x
column_pending
        lda #29
        suba prefix_len
        beq column_consumed
        sta rows_left
        jsr paint_column_part
column_consumed
        clr prefix_len
        lda strip_pos
        adda strip_step
        sta strip_pos
        dec remaining
        bne column_pending
        puls x
        ; On a partial column turn, spend the spare work on the row
        ; that will enter next, rather than another horizontal column.
        ldb heading
        bitb #1
        beq more_columns
        tst multi_strip
        lbne remember_window
        lda target_y
        cmpb #1
        beq turn_down
        tsta
        lbeq remember_window
        deca
        bra turn_prepare
turn_down
        cmpa #140
        lbhs remember_window
        adda #29
turn_prepare
        sta strip_pos
        stb 16,x
        ifdef PHASE4
        ; A perpendicular prefix does not carry any painted row tiles.
        lda #8
        else
        lda prepared+1
        adda #row_budget
        endc
        sta span_len
        sta 17,x
        pshs x
        jsr paint_row_part
        puls x
        lbra remember_window
more_columns
        lda strip_pos
        cmpa #109
        lbhs remember_window
        lda #29
        ifdef PHASE4
        ldb #5
        else
        ldb #row_budget-1
        endc
        jsr plan_prefix
        lbeq remember_window
        sta rows_left
        pshs x
        jsr paint_column_part
        puls x
        lbra remember_window

paint_column_part
        ifdef PHASE4
        jsr p4_clip_column
        else
        lda ring_y
        endc
        adda prefix_len
        anda #63
        sta physical
        lda target_y
        adda prefix_len
        sta ty
        ifdef PHASE4_DISK
        jsr disk_stage_column
        else
        ; Two consecutive map pages cover any 29-row source strip.
        lda ty
        rola
        rola
        rola
        anda #3
        adda #48
        sta MMU+4
        inca
        sta MMU+5
        lda ty
        anda #63
        ldb #128
        mul
        adda #$80
        addb strip_pos
        tfr d,x
        ldy #$0200
        lda #29
        suba rows_left
        ldb #5
        mul
        addd #stage_columns
        tfr d,u
        ldb #128
        jmp ,u
stage_columns
        include "columns.inc"
        ifne *-stage_columns-29*5
        error "unexpected column staging size"
        endc
        endc
        lda strip_pos
        ldb #4
        mul
        addd #8
        subb align_x
        sbca #0
        std left_edge
        ldy #$0200
column_page
        lda physical
        lsra
        lsra
        adda cache_page
        sta MMU+2
        inca
        sta MMU+3
        ldu #$c000
        ldb physical
        cmpb #29
        bhs column_single
        ifdef PHASE4
p4_col_dual
        ; Keep the mirrored row coherent even while scanout uses the ring.
        ; Upward wrap can expose this copy on the next buffer visit.
        lda MMU+2
        ldu #$c040
        adda #16
        else
        ldu #$c080
        adda #15
        endc
        sta MMU+4
        inca
        sta MMU+5
column_single
        andb #3
        tfr b,a
        lsla
        lsla
        lsla
        adda #$40
        adda left_edge
        ldb left_edge+1
        tfr d,x
        lda physical
        anda #3
        beq column_zero
        deca
        beq column_one
        deca
        beq column_two
        bra column_three
column_zero
        ldb ,y+
        jsr [b,u]
        dec rows_left
        beq columns_complete
        leax $0800,x
        ; The mirror ends after the first tile of page seven.
        lda physical
        cmpa #28
        bne column_one
        ldu #$c000
column_one
        ldb ,y+
        jsr [b,u]
        dec rows_left
        beq columns_complete
        leax $0800,x
column_two
        ldb ,y+
        jsr [b,u]
        dec rows_left
        beq columns_complete
        leax $0800,x
column_three
        ldb ,y+
        jsr [b,u]
        dec rows_left
        beq columns_complete
        lda physical
        adda #4
        anda #$3c
        sta physical
        lbra column_page
columns_complete
        rts

draw_span
        ifdef PHASE4
        jsr p4_clip_span
        tst span_len
        bne p4_span_nonempty
        rts
p4_span_nonempty
        endc
        ifdef PHASE4_DISK
        lda ty
        ldb tx
        jsr disk_tile_address
        jsr disk_span_source
        else
        lda ty
        rola
        rola
        rola
        anda #3
        adda #48
        sta MMU+4
        lda ty
        anda #63
        ldb #128
        mul
        addb tx
        adda #$80
        tfr d,y
        endc
        lda tx
        ldb #4
        mul
        addd #8
        subb align_x
        sbca #0
        std left_edge
        ldu #paint_span_table
        lda physical
        cmpa #29
        lbhs single_span
        ifndef PHASE4_DISK
        ; Reuse the boot loader area for the tile list before remapping
        ; its aperture to the mirror, 16 physical pages above the ring.
        ldx #$0200
        ldb span_len
        incb
        lsrb
        lda #21
        pshs b
        suba ,s+
        lsla
        lsla
        leau stage_ids,pcr
        jmp a,u
stage_ids
        include "stage.inc"
        ldy #$0200
        endc
        ldu #dual_span_table
        lda physical
        ifdef PHASE4
        tfr a,b
        endc
        lsra
        lsra
        adda cache_page
        ifdef PHASE4
        sta MMU+2
        inca
        sta MMU+3
        adda #15
        else
        adda #16
        endc
        sta MMU+4
        inca
        sta MMU+5
        ifdef PHASE4
        bra p4_span_mapped
        else
        lda physical
        endc
single_span
        tfr a,b
        lsra
        lsra
        adda cache_page
        sta MMU+2
        inca
        sta MMU+3
p4_span_mapped
        andb #3
        lslb
        lslb
        lslb
        tfr b,a
        adda #$40
        clrb
        addd left_edge
        tfr d,x
        lda span_len
        deca
        sta count               ; tiles after the current one
span_tile
        ldb ,y+
        jsr [b,u]
        leax 4,x
        dec count
        bpl span_tile
        rts

; First two IDs match. Consume up to two more without crossing the
; requested prefix. Advance X for all but the caller's final four bytes.
solid_run
        pshs d
        ldb ,y+
        dec count
        beq run_two
        cmpb ,y
        bne run_two
        leay 1,y
        dec count
        beq run_three
        cmpb ,y
        bne run_three
        leay 1,y
        dec count
        puls d
        pshs y,u
        tfr d,y
        cmpu #dual_span_table
        bne single_four
        leax $4000,x
        jsr fill_4
        leax -$4000,x
single_four
        jsr fill_4
        leax 12,x
        puls y,u,pc
run_three
        puls d
        pshs y,u
        tfr d,y
        cmpu #dual_span_table
        bne single_three
        leax $4000,x
        jsr fill_3
        leax -$4000,x
single_three
        jsr fill_3
        leax 8,x
        puls y,u,pc
run_two
        puls d
        pshs y,u
        tfr d,y
        cmpu #dual_span_table
        bne single_two
        leax $4000,x
        jsr fill_2
        leax -$4000,x
single_two
        jsr fill_2
        leax 4,x
        puls y,u,pc
        include "painters.inc"
        include "span.inc"
