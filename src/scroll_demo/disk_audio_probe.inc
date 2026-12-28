; The last payload read has completed. Probe in ROM mode and write into
; the staged low page so relocation carries the settings into $1500.
        include "disk_audio_layout.inc"
probe_base      equ STAGE+DISK_SETTINGS
probe_mask      equ probe_base
probe_source    equ probe_base+1
probe_mpi       equ probe_base+5
probe_original  equ probe_base+6
probe_slots     equ probe_base+7
probe_end       equ probe_base+aud_settings_end-DISK_SETTINGS

disk_probe_audio
        lda #DISK_STAGE_FIRST+9
        sta MMU+2
        lda #$6c                ; CTS ROM window and SCS I/O enabled
        sta $ff90
        sta $ffde
        ldx #probe_base
probe_clear
        clr ,x+
        cmpx #probe_slots
        blo probe_clear
        lda #$ff
probe_clear_slots
        sta ,x+
        cmpx #probe_end
        blo probe_clear_slots
        lda #aud_internal
        sta probe_mask
        lda $ff7f
        sta probe_original
        ; Test the selector echo including the MPI's pulled-high bits.
        ; Comparing only the slot bits can accept a floating data bus.
        lda #$11
        sta $ff7f
        lda $ff7f
        cmpa #$dd
        bne probe_direct
        lda #$22
        sta $ff7f
        lda $ff7f
        cmpa #$ee
        bne probe_direct
        inc probe_mpi
        clr probe_slot
probe_next_slot
        lda probe_original
        anda #3
        cmpa probe_slot
        beq probe_skip_slot     ; SCS slot used by the boot disk controller
        lda probe_slot
        ldb #17
        mul
        stb $ff7f
        bsr probe_device
probe_skip_slot
        inc probe_slot
        lda probe_slot
        cmpa #4
        blo probe_next_slot
        bra probe_restore
probe_direct
        lda probe_original
        sta $ff7f
        lda #$ff
        sta probe_slot
        bsr probe_device
probe_restore
        lda probe_original
        sta $ff7f
        ldx #probe_priority
probe_choose
        ldd ,x++
        bita probe_mask
        beq probe_choose
        stb probe_source
        rts

probe_device
        ldd $c006
        cmpd #$00ea
        beq probe_done
        bsr probe_gmc
        bsr probe_ay
        lbsr probe_ssc
        ldx #$c007
        ldy #probe_orch_name
probe_orch
        lda ,y+
        cmpa ,x+
        bne probe_done
        cmpy #probe_orch_end
        blo probe_orch
        ldd #$0803
probe_record
        bita probe_mask
        bne probe_done
        ora probe_mask
        sta probe_mask
        ldx #probe_slots
        lda probe_slot
        sta b,x
probe_done
        rts

probe_gmc
        clr $ff40
        ldx #$c000
        ldy #probe_rom
probe_save_rom
        ldd ,x++
        std ,y++
        cmpx #$c010
        blo probe_save_rom
        lda #1
        sta $ff40
        ldx #$c000
        ldy #probe_rom
probe_compare_rom
        ldd ,x++
        cmpd ,y++
        bne probe_gmc_found
        cmpx #$c010
        blo probe_compare_rom
        clr $ff40
        rts
probe_gmc_found
        clr $ff40
        ldx #$c000
        ldy #probe_rom
probe_gmc_restore_check
        ldd ,x++
        cmpd ,y++
        bne probe_gmc_no_card
        cmpx #$c010
        blo probe_gmc_restore_check
        ldd #$0100
        lbra probe_record
probe_gmc_no_card
        rts

probe_ay
        clr $ff5c
        lda $ff5d
        pshs a
        lda #$55
        sta $ff5d
        clr $ff5c
        lda $ff5d
        cmpa #$55
        bne probe_ay_restore
        lda #$aa
        sta $ff5d
        clr $ff5c
        lda $ff5d
        cmpa #$aa
        bne probe_ay_restore
        puls a
        sta $ff5d
        lda #7
        sta $ff5c
        lda $ff5d
        ora #$3f
        sta $ff5d
        ldd #$2005
        lbra probe_record
probe_ay_restore
        puls a
        sta $ff5d
        rts

probe_ssc
        lda #1
        sta $ff7d
        clr $ff7d
        clrb
probe_ssc_wait
        lda $ff7e
        bpl probe_ssc_next
        cmpa #$ff
        beq probe_ssc_next
        anda #$1f
        cmpa #$1f
        beq probe_ssc_found
probe_ssc_next
        decb
        bne probe_ssc_wait
        rts
probe_ssc_found
        ; Some SSCs decode $FF7D/E regardless of SCS. Seeing the same
        ; device from multiple slots makes the slot unknowable. Use $FF
        ; in that case, meaning no MPI change is needed for this backend.
        lda probe_mask
        bita #$40
        beq probe_ssc_first
        lda #$ff
        sta probe_slots+6
        rts
probe_ssc_first
        ldd #$4006
        lbra probe_record

probe_priority
        fcb 1,0,32,5,64,6,8,3,4,2,2,1,16,4
probe_orch_name
        fcc "ORCHESTRA-90/CC"
probe_orch_end
probe_slot fcb 0
probe_rom fill 0,16
