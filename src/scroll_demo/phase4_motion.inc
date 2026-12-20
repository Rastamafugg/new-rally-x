; Phase 4 segment motion; generated pursuit still chooses every junction.
p4_rv_step
        lda 8,u
        beq p4_rv_need_steer
        adda rv_steps
        cmpa #24
        bhs p4_rv_batch
        sta 8,u
        lda 4,u
        bita #1
        bne p4_fast_y
        bita #2
        bne p4_fast_x_neg
        clra
        ldb rv_steps
        addd ,u
        std ,u
        lbra p4_rv_batch_done
p4_fast_x_neg
        ldd ,u
        subb rv_steps
        sbca #0
        std ,u
        lbra p4_rv_batch_done
p4_fast_y
        bita #2
        bne p4_fast_y_neg
        clra
        ldb rv_steps
        addd 2,u
        std 2,u
        lbra p4_rv_batch_done
p4_fast_y_neg
        ldd 2,u
        subb rv_steps
        sbca #0
        std 2,u
        lbra p4_rv_batch_done
p4_rv_need_steer
        jsr p4_rv_steer
p4_rv_batch
p4_batch_ready
        lda #24
        suba 8,u
        cmpa rv_steps
        bls p4_batch_size
        lda rv_steps
p4_batch_size
        sta rv_candidate
        adda 8,u
        sta 8,u
        lda rv_steps
        suba rv_candidate
        sta rv_steps
        lda 4,u
        ; Select world X or Y without using the heading as the offset.
        ldx p4_ptr
        bita #1
        beq p4_batch_position
        leax 2,x
p4_batch_position
        bita #2
        bne p4_batch_negative
        clra
        ldb rv_candidate
        addd ,x
        bra p4_batch_store
p4_batch_negative
        ldd ,x
        subb rv_candidate
        sbca #0
p4_batch_store
        std ,x
        lda 8,u
        cmpa #24
        bne p4_batch_next
        clr 8,u
        ldb 4,u
        lslb
        ldx #directions
        ldd b,x
        adda 6,u
        addb 7,u
        std 6,u
p4_batch_next
        tst rv_steps
        lbne p4_rv_step
p4_rv_batch_done
