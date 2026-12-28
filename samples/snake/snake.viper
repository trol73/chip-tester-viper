#include "syscalls.viperh"

const COLOR_BG     = 0x0000
const COLOR_SNAKE  = 0x07E0
const COLOR_FOOD   = 0xF133

const SCREEN_WIDTH = 128
const SCREEN_HEIGHT = 160

const GRID_W = SCREEN_WIDTH/8
const GRID_H = SCREEN_HEIGHT/8

const DIR_UP    = 0
const DIR_DOWN  = 1
const DIR_LEFT  = 2
const DIR_RIGHT = 3


const MAX_SNAKE_LEN = 100


var headDir: byte

var foodX: byte
var foodY: byte

var snakeLen: byte

var rndSeed: byte
var rndSeedInit: byte
var foodFound: byte

var buf: byte[32]
var snakeXY: byte[MAX_SNAKE_LEN*2]



proc init() {	
	call	fillScreen(COLOR_BG)
	
	snakeXY[0] = r4 = GRID_W/2
	snakeXY[1] = r5 = GRID_H/2
	snakeLen = r0 = 1
	rndSeed = r0
	headDir = r0 = DIR_RIGHT
	
	rndSeedInit = r0 = 0
	
	call	drawSnake()
	call	makeRandomFood()
}

proc main_loop() {
	r2 = 0
	loop(r1 = 200) {
		keyRead()
		if (r0 != 0) {
			r2 = r0
			r0 = rndSeedInit
			if (r0 == 0) {
				rndSeed = ++r1
				rndSeedInit = r1
				r1--
			}
		} else {
			keyRead()
			r2 = r0
		}
	}
	
	r0 = r2
	if (r0 == 0) {
		rjmpf nextStep()
	}

	r7 = r0	; сохряняем маску клавиш
	
	if (r0 &= KEY_UP) {
		rjmp	moveTo(DIR_UP)
	}

	r0 = r7
	if (r0 &= KEY_DOWN) {
		rjmp	moveTo(DIR_DOWN)
	}


	r0 = r7
	if (r0 &= KEY_LEFT) {
		rjmp	moveTo(DIR_LEFT)
	}

	r0 = r7
	if (r0 &= KEY_RIGHT) {
		rjmp	moveTo(DIR_RIGHT)
	}
	
	r0 = r7
	if (r0 &= KEY_ENTER) halt


	;no_key:
	rjmp	nextStep()

}

proc moveTo(dir: r0) {
	headDir = dir
	nextStep()
}

proc nextStep() {
	use r4 as x
	use r5 as y
	use r6 as dir
	
	x = snakeXY[0]
	y = snakeXY[1]
	dir = headDir


	r0 = dir
	if (r0 == DIR_UP) {
		y--
		jp move_end
		y = r0 = GRID_H-1
		rjmp move_end
	}

	r0 = dir
	if (r0 == DIR_DOWN) {
		y++
		r0 = y
		if (r0 >= GRID_H) {
			y = r0 = 0
		}
		jmp move_end
	}
	

	r0 = dir
	if (r0 == DIR_LEFT) {
		x--
		JP move_end
		x = r0 = GRID_W-1
		rjmp move_end
	}
	
	; right
	x++
	r0 = x
	if (r0 >= GRID_W) {
		x = r0 = 0
	}

move_end:
	; стереть старый хвост в snake[len]
	
	; Проверяем коллизии
	handleFoodCollision(x: x, y: y)


	saveregs (RY) {
		r0 = snakeLen
		r0 *= 2		
		RX = snakeXY
		add r2, r0
		r0 = 0
		adc r3, r0
		; Сейчас RX показывает на первый байт после тела, X (стираемый хвост)
	
		RX++ ; Y стираемого хвоста
		RY = RX
		RZ = RX
		RZ--
		RZ--
		
		
		loop (r1 = snakeLen) {
			mem[RY--] = r0 = mem[RZ--]
			mem[RY--] = r0 = mem[RZ--]			
		}

		r0 = foodFound
		if (r0 == 0) {
			RZ = RX
			r5 = mem[RZ--]
			r4 = mem[RZ]
			;eraseSnakeTail(x: r4, y: r5)
			call	eraseSnakeTail()
		} else {
			snakeLen = r0 = snakeLen+1
		}
	}
	
	; Новые координаты головы
	call	checkSnakeCollision(x: x, y: y)
	jz		gameOver()	
	
	snakeXY[0] = x
	snakeXY[1] = y
	
	call 	drawSnake()

	jmp main_loop	
}

inline proc handleFoodCollision(x: r1, y: r2) {
	foodFound = r0 = 0
	r0 = foodX
	if (x == r0) {
		r0 = foodY
		if (y == r0) {
;			call	clearFood(x: r1, y: r2)
			call	makeRandomFood
;			snakeLen = r0 = snakeLen+1
			foodFound = r0 = 1
		}
	}
}


proc eraseSnakeTail(x: r4, y: r5) {
	rjmp	drawSnakeBy(color: COLOR_BG, x: r4, y: r5)
}

proc drawSnake(x: r4, y: r5) {
	drawSnakeBy(color: COLOR_SNAKE, x: r4, y: r5)
}

proc drawSnakeBy(color: RX, x: r4, y: r5) {
	setBackground(color)

	r1 = r0 = y * 8 + 4
	r0 = x * 8 + 4

;	fillRect(x: r0, y: r1, width: 8, height: 8)
	fillCircle(x: r0, y: r1, r: 4)

	ret
}


proc drawFood(x: r6, y: r7) {
	setColor(COLOR_FOOD)
@drawFood_:
	r1 = r0 = y * 8 + 1
	r0 = x * 8 + 1

	drawRect(x: r0, y: r1, width: 6, height: 6)
	
	ret
}


; random_next — обновить seed (R0) по LFSR
proc random() -> (rnd: r0) {
	r1 = r0 = rndSeed
	if (r0 &= 1) {
		; бит 0 = 1 → сдвиг + XOR 0xB8
		r0 = (r1 >> 1) ^ 0xB8
		rjmp end
	}
	r0 = r1 >> 1
end:	
	rndSeed = r0
	ret
}


proc makeRandomFood() {
	use r6 as x
	use r7 as y
	
	call	random() -> r0
	r0 &= 0x0f
	foodX = r0
	x = r0
	
	call	random() -> r0
	r0 &= 0x0f
	y = r0
	foodY = r0
	
	
	call		checkSnakeCollision(x: x, y: y)
	jz			makeRandomFood
	rjmp		drawFood(x: foodX, y: foodY)
}


proc checkSnakeCollision(x: r2, y: r3) {	; -> устанавливает ZF при коллизии
	RZ = snakeXY
	loop (r1 = snakeLen) {
		r0 = mem[RZ++] ; x
		if (x == r0) {
			r0 = mem[RZ++] ; y
			if (y == r0) {
				;r0 &= 0 ; Установить ZF
				ret
			}
		} else {
			RZ++
		}
	}
	r0 |= 0xff	; Сбросить ZF
	ret
}


proc gameOver() {
	loop (r0 = 10) {
		saveregs(r0) {
			call	fillScreen(0xffff)
			keyRead()
			call	fillScreen(COLOR_BG)			
			keyRead()
		}
	}
	

	setColor(0xffff)
	setFont(FONT_13x15)
	call	drawStr(x: 25, y: 30, str: str_game_over, len: sizeof(str_game_over))
	call	drawStr(x: 10, y: 70, str: str_your_score, len: sizeof(str_your_score))
	r3 = 0
	r2 = snakeLen
	fillWord(x: 93, y: 71, w: RX)
	
	setColor(0xDEAD)
	setFont(FONT_5x7)
	call	drawStr(x: 1, y: SCREEN_HEIGHT-9, str: str_exit, len: sizeof(str_exit))
	call	drawStr(x: 67, y: SCREEN_HEIGHT-9, str: str_play_again, len: sizeof(str_play_again))

	call	waitKeyReleased()

	loop {
		keyWait()
		r7 = r0
		if (r0 == KEY_LEFT) {
			halt
		}
		if (r0 == KEY_RIGHT) {
			call	waitKeyReleased()
			jmp	init
		}
	}
}

	
	

proc fillScreen(color: RX) {
	setBackground(RX)
	fillRect(x: 0, y: r0, width: SCREEN_WIDTH, height: SCREEN_HEIGHT)	
	ret
} 

proc waitKeyReleased() {
	keyRead()
	jnz waitKeyReleased
	ret
}

proc drawStr(x: r0, y: r1, str: RZ, len: r2) {
	saveregs (r1) {
		copyPrgToMem(dest: buf, src: str, len: len)
	}
	drawString(x: x, y: y, s: buf)
	ret
}

proc str_game_over() {
	byte[] { "Game over!", 0 }
}

proc str_your_score() {
	byte[] { "Your score:", 0 }
}

proc str_exit() {
	byte[] { "Exit", 0 }
}

proc str_play_again() {
	byte[] { "Play again", 0 }
}

