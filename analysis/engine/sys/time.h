#pragma once
#include <winsock.h>
#include <windows.h>
static __inline int gettimeofday(struct timeval *tv, void *tz) {
    FILETIME ft; ULARGE_INTEGER t; GetSystemTimeAsFileTime(&ft);
    t.LowPart = ft.dwLowDateTime; t.HighPart = ft.dwHighDateTime;
    t.QuadPart = t.QuadPart / 10 - 11644473600000000ULL;
    tv->tv_sec = (long)(t.QuadPart / 1000000); tv->tv_usec = (long)(t.QuadPart % 1000000); return 0; }
