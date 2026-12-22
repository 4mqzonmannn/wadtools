/* What quickjs expects of GCC, for MSVC. */
#pragma once
#pragma warning(disable: 4244 4267 4018 4146 4305 4090 4996 4028 4113 4133)
#define _CRT_SECURE_NO_WARNINGS
#define __attribute__(x)
#define __attribute(x)
#include <intrin.h>
#include <malloc.h>
#include <time.h>
#include <stdint.h>
typedef intptr_t ssize_t;
#define __builtin_expect(x, y) (x)
#define __builtin_frame_address(n) _AddressOfReturnAddress()
static __inline int __builtin_clz(unsigned a) { unsigned long i; _BitScanReverse(&i, a); return 31 - i; }
static __inline int __builtin_clzll(unsigned long long a) { unsigned long i; _BitScanReverse64(&i, a); return 63 - i; }
static __inline int __builtin_ctz(unsigned a) { unsigned long i; _BitScanForward(&i, a); return i; }
static __inline int __builtin_ctzll(unsigned long long a) { unsigned long i; _BitScanForward64(&i, a); return i; }
#include <math.h>
#pragma function(fabs, floor, ceil, sqrt, acos, asin, atan, atan2, cos, exp, log, pow, sin, tan, cosh, sinh, tanh, log10, fmod)
