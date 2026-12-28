; Disk-only routines in the fixed $E000 window on physical $3F.
; The CoCo 3's fixed vector pointers lead to the trampolines below.
field_irq
        lda GIRQ
        bita #VBORD
        beq disk_irq_done
        inc >fields
disk_irq_done
        rti
disk_spurious
        rti
disk_irq_fields
        fcb 0

        ; CoCo 3 hardware vectors in the internal ROM point into this
        ; RAM trampoline range even when the machine is in all-RAM mode.
        fill 0,$feee-*
        jmp disk_spurious       ; SWI3
        jmp disk_spurious       ; SWI2
        jmp disk_spurious       ; FIRQ
        jmp field_irq           ; IRQ
        jmp disk_spurious       ; SWI
        jmp disk_spurious       ; NMI
        ifgt *-$fff0
        error "Fixed disk code overlaps vectors"
        endc
        fill 0,$fff0-*
        fdb disk_spurious,disk_spurious,disk_spurious,disk_spurious
        fdb field_irq,disk_spurious,disk_spurious,runtime
disk_fixed_end
