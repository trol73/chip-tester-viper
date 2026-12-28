#include "syscalls.viperh"
#include "z80_pinout.viperh"

const SCREEN_WIDTH = 128
const SCREEN_HEIGHT = 160

const BUS_AL = 0
const BUS_AH = 1
const BUS_D  = 2


var db_is_output: byte
var db_write_val: byte
var loop_cnt: byte
var ram: byte[1024]


#define BUS_READ_MEM		(!nRD && !nMREQ)
#define BUS_WRITE_MEM	(!nWR && !nMREQ)
#define BUS_READ_IO		(!nRD && !nIOREQ)
#define BUS_WRITE_IO		(!nWR && !nIOREQ)


proc main() {
	disableChip()
	setBackground(0x0000)
	setFont(FONT_5x7)
	setColor(0xffff)
	fillRect(x: 0, y: r0, width: SCREEN_WIDTH, height: SCREEN_HEIGHT)	
	copyPrgToMem(dest: ram, src: buses_data, len: sizeof(buses_data))
	busesDefine(ram)
	copyPrgToMem(dest: ram, src: ram_data, len: sizeof(ram_data))

	db_is_output = r0 = 0
	db_write_val = r0
	loop_cnt = r0

	pinOutput(CLK)
	pinOutput(nWAIT)
	pinOutput(nINT)
	pinOutput(nNMI)
	pinOutput(nRESET)
	pinOutput(nBUSREQ)

	powerPlus(VCC)
	powerMinus(GND)

	pinSet(nWAIT)
	pinSet(nINT)
	pinSet(nNMI)
	pinSet(nBUSREQ)

;writeBus('D', 0)
;set('~WAIT', '~INT', '~NMI', '~BUSREQ')

	call reset()
	loop {
		main_loop()
	}
}

inline proc main_loop() {
	r0 = loop_cnt + 1
	if (r0 == 10) {
		loop_cnt = r0 = 0
		keyRead() -> r0
		if (r0 != 0) {
			disableChip()
			powerDisable()
			HALT
		}
	} else {
		loop_cnt = r0
	}
		
	pinToggle(CLK)
	
	
	; ~RD = 0: ЦП выполняет цикл чтения данных из памяти или устройства ввода-вывода
	if (!nRD) {
		if (nMREQ) {
			fillCharXY(x: 30, y: 1, ch: 'I')
		} else {
			fillCharXY(x: 30, y: 1, ch: 'R')
		}
		r0 = db_is_output
		if (r0 == 0) {
			db_is_output = ++r0
			busOutput(BUS_D)
		}
	} else {
		fillCharXY(x: 30, y: 1, ch: ' ') 
		r0 = db_is_output
		if (r0 != 0) {
			db_is_output = r0 = 0
			busInputReset(BUS_D)
		}
	}

	; ~WR = 0: процессор выдает на ШД данные, предназначенные для записи в адресованную ячейку памяти или устройство вывода	
	if (!nWR) {
		if (nMREQ) {
			fillCharXY(x: 40, y: 1, ch: 'O') 
		} else {
			fillCharXY(x: 40, y: 1, ch: 'W') 
		}
	} else {
		fillCharXY(x: 40, y: 1, ch: ' ') 
	}

	if (!nMREQ && !nRD) {
		busRead(BUS_AH) -> r3
		busRead(BUS_AL) -> r2
		fillHexWord(x: 1, y: 1, w: RX)
	
		RZ <- RX + ram
		busWrite(bus: BUS_D, v: mem[RZ])

	}

}

proc reset() {
	pinClr(nRESET)
	loop (r1 = 20) {
		pinToggle(CLK)
	}
	pinSet(nRESET)
	ret
}



proc buses_data() {
	byte[] {
		A0, A1, A2, A3, A4, A5, A6, A7,
		A8, A9, A10, A11, A12, A13, A14, A15,
		D0, D1, D2, D3, D4, D5, D6, D7,
		BUS_TABLE_END
	}
}

proc ram_data() {
	byte[] {
		0x0E, 0x00,        ; ld   C, 0
		0x06, 0x00,        ; ld   B, 0
		0xED, 0x71,        ; out  (C),0
		0x03,              ; inc  BC
		0xC3, 0x04, 0x00   ; jp   0x0004
	}	
}