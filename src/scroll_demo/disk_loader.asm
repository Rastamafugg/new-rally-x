        pragma nodollarlocal,6809
        setdp $00
        include "disk_layout.inc"

; Disk BASIC's DSKCON vector and parameter table for drive 0.
DSKCON  equ $c004
DCOP    equ $ea
DCDRIVE equ $eb
DCTRACK equ $ec
DCSECT  equ $ed
DCBUF   equ $ee
DCSTAT  equ $f0
MMU     equ $ffa0
FAT     equ $3600
SECTOR  equ $3700
HEADER  equ $3800
STATUS  equ $35ff
STAGE   equ $4000
HANDOFF equ $6000

        org $2600
entry
        pshs cc,a,dp
        clra
        tfr a,dp
        sts basic_stack
        lds #$3fff
        lda #1
        sta STATUS
        clr sectors_read
        clr sectors_read+1
        lda MMU+2
        sta saved_window

        ldd #$1102              ; FAT at track 17, sector 2
        ldx #FAT
        lbsr disk_read
        lda #3
        sta dir_sector
directory_sector
        lda #17
        ldb dir_sector
        ldx #SECTOR
        lbsr disk_read
directory_entry
        lda ,x
        cmpa #$ff
        lbeq bad_directory
        cmpa #$00
        beq next_entry
        ldy #payload_name
        clrb
compare_name
        lda b,x
        cmpa ,y+
        bne next_entry
        incb
        cmpb #11
        blo compare_name
        ldd 11,x
        cmpd #$0200             ; machine-language, binary
        lbne bad_directory
        ldd 14,x
        cmpd #256               ; payload always ends on a sector boundary
        lbne bad_directory
        lda 13,x
        sta first_granule
        tfr a,b
        ldx #FAT
        ldy #0
        bra validate_chain
next_entry
        leax 32,x
        cmpx #SECTOR+256
        blo directory_entry
        inc dir_sector
        lda dir_sector
        cmpa #19
        blo directory_sector
        lbra bad_directory

validate_next
        ldb chain_link
validate_chain
        cmpb #68
        lbhs bad_fat
        stb chain_link
        tfr y,d
        addd #9
        tfr d,y
        cmpy #612               ; 68 granules * 9 sectors, bounds cycles
        lbhi bad_fat
        ldb chain_link
        ldb b,x
        stb chain_link
        cmpb #68
        blo validate_next
        subb #$c1
        cmpb #8
        lbhi bad_fat
        clra
        addd #-8
        leay d,y
        sty sectors_total
        cmpy #2
        lblo bad_fat
        lda first_granule
        sta granule
        clr granule_sector
        ldx #HEADER
        lbsr file_sector
        ldx #HEADER+256
        lbsr file_sector

        ldd HEADER
        cmpd #$4e52             ; NR
        lbne bad_header
        ldd HEADER+2
        cmpd #$5844             ; XD
        lbne bad_header
        ldd HEADER+4
        cmpd #$0110             ; version 1, 16 page records
        lbne bad_header
        ldd HEADER+6
        cmpd sectors_total
        lbne bad_header
        ldu #HEADER+8
        ldx #HEADER+12
        ldy #HEADER+512
        lbsr check_crc
        ldx #HEADER+12
        stx record
        lda #DISK_STAGE_FIRST
        sta stage_page
page_loop
        ldx record
        ldb stage_page
        subb #DISK_STAGE_FIRST
        ldy #destinations
        lda b,y
        cmpa ,x
        lbne bad_header
        ldd 2,x
        lbeq bad_header
        cmpd #DISK_PAGE_BYTES
        lbhi bad_header
        std encoded_left
        lda stage_page
        sta MMU+2
        ldu #STAGE
        ldy #SECTOR+256         ; first byte forces a read
        lda 1,x
        beq raw_page
        cmpa #1
        lbne bad_header
rle_token
        bsr input_byte
        bita #$80
        bne rle_run
        inca
        tfr a,b
rle_literal
        bsr input_byte
        bsr output_byte
        decb
        bne rle_literal
        bra rle_continue
rle_run
        anda #$7f
        adda #3
        tfr a,b
        bsr input_byte
rle_repeat
        bsr output_byte
        decb
        bne rle_repeat
rle_continue
        cmpu #STAGE+DISK_PAGE_BYTES
        blo rle_token
        bra page_check
raw_page
        ldd encoded_left
        cmpd #DISK_PAGE_BYTES
        bne bad_header
raw_byte
        bsr input_byte
        sta ,u+
        cmpu #STAGE+DISK_PAGE_BYTES
        blo raw_byte
page_check
        ldd encoded_left
        bne bad_encoding
        ldu record
        leau 4,u
        ldx #STAGE
        ldy #STAGE+DISK_PAGE_BYTES
        lbsr check_crc
        ldx record
        leax 8,x
        stx record
        inc stage_page
        lda stage_page
        cmpa #DISK_STAGE_LAST+1
        lblo page_loop
        ldd sectors_read
        cmpd sectors_total
        bne bad_fat
        lbra relocate

output_byte
        cmpu #STAGE+DISK_PAGE_BYTES
        bhs bad_encoding
        sta ,u+
        rts
input_byte
        ldx encoded_left
        beq bad_encoding
        leax -1,x
        stx encoded_left
        cmpy #SECTOR+256
        blo input_ready
        ldx #SECTOR
        bsr file_sector
        leay ,x
input_ready
        lda ,y+
        rts

bad_directory
        lda #$e1
        bra failed
bad_fat
        lda #$e2
        bra failed
bad_header
        lda #$e3
        bra failed
bad_encoding
        lda #$e4
        bra failed
bad_crc
        lda #$e5
        bra failed
bad_io
        lda #$e6
failed
        sta STATUS
        lda saved_window
        sta MMU+2
        lds basic_stack
        puls cc,a,dp,pc

; Read the next sector into X. DECB splits each track into two
; nine-sector granules and excludes track 17 from file storage.
file_sector
        pshs d,y
        ldd sectors_read
        cmpd sectors_total
        bhs bad_fat
        addd #1
        std sectors_read
        lda granule
        lsra
        ldb granule_sector
        bcc sector_lower
        addb #9
sector_lower
        incb
        cmpa #17
        blo sector_read
        inca
sector_read
        bsr disk_read
        inc granule_sector
        lda granule_sector
        cmpa #9
        blo sector_done
        clr granule_sector
        ldy #FAT
        ldb granule
        lda b,y
        sta granule
sector_done
        puls d,y,pc

disk_read
        std DCTRACK
        stx DCBUF
        ; Disk BASIC owns PAR2 during DSKCON. Resume staging on return.
        lda MMU+2
        pshs a
        lda saved_window
        sta MMU+2
        lda #2
        sta DCOP
        clr DCDRIVE
        jsr [DSKCON]
        tst DCSTAT
        bne bad_io             ; failed restores BASIC's PAR2 and stack
        puls a
        sta MMU+2
        rts

; IEEE CRC-32. The reflected state is stored most significant byte first.
; X..Y is the range and U points to the big-endian expected checksum.
check_crc
        ldd #$ffff
        std crc_state
        std crc_state+2
crc_byte
        ldb ,x+
        eorb crc_state+3
        clra
        aslb
        rola
        aslb
        rola
        pshs x
        ldx #crc_table
        leax d,x
        clra
        ldb crc_state
        eora ,x
        eorb 1,x
        pshs d
        ldd crc_state+1
        eora 2,x
        eorb 3,x
        std crc_state+2
        puls d,x
        std crc_state
        pshs y
        cmpx ,s++
        blo crc_byte
        ldd crc_state
        coma
        comb
        cmpd ,u
        lbne bad_crc
        ldd crc_state+2
        coma
        comb
        cmpd 2,u
        lbne bad_crc
        rts

relocate
        orcc #$50
        clr $ff40               ; motor off before the disk ROM is unmapped
        lbsr disk_probe_audio
        sta $ffdf               ; make physical pages $3C-$3F writable
        lda #DISK_HANDOFF_PAGE
        sta MMU+3
        ldx #stub
        ldu #HANDOFF
relocate_byte
        lda ,x+
        sta ,u+
        cmpx #stub_end
        blo relocate_byte
        jmp HANDOFF

; Position independent. Neither copy window can hide the stack or this code.
stub
        lds #HANDOFF+$1fff
        leay stub_destinations,pcr
        ldb #DISK_STAGE_FIRST
stub_page
        stb MMU+2
        lda ,y+
        sta MMU+1
        ldx #STAGE
        ldu #$2000
stub_byte
        ldd ,x++
        std ,u++
        cmpx #STAGE+DISK_PAGE_BYTES
        blo stub_byte
        ldb MMU+2
        andb #$3f
        incb
        cmpb #DISK_STAGE_LAST+1
        blo stub_page
        lda #DISK_LOW
        sta MMU
        lda #DISK_EXEC
        sta MMU+1
        lda #DISK_OWNER_1
        sta MMU+7
        lds #$1fff
        jmp $2000
stub_destinations
destinations equ stub_destinations
        fcb DISK_TILE_FIRST,DISK_TILE_SECOND,DISK_EFFECTS,DISK_AUDIO,DISK_PAINTER,DISK_CARS_0,DISK_CARS_1,DISK_GAME
        fcb DISK_TEXT,DISK_LOW,DISK_EXEC,DISK_HUD,DISK_CARS_2,DISK_CARS_3
        fcb DISK_OWNER_0,DISK_OWNER_1
stub_end

payload_name fcc "NRXPAY  BIN"
basic_stack fdb 0
sectors_read fdb 0
sectors_total fdb 0
encoded_left fdb 0
record fdb 0
crc_state fdb 0,0
saved_window fcb 0
dir_sector fcb 0
first_granule fcb 0
chain_link fcb 0
granule fcb 0
granule_sector fcb 0
stage_page fcb 0
        include "disk_audio_probe.inc"
crc_table includebin "crc32.bin"
        ifgt *-STATUS
        error "Disk loader collides with its workspace"
        endc
        end entry
