#include <android/log.h>
#include <atomic>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>
#include <elf.h>
#include <jni.h>
#include <link.h>
#include <pthread.h>
#include <sys/mman.h>
#include <sys/time.h>
#include <unistd.h>

#define LOG_TAG "FloriServerTimeHook"
#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, LOG_TAG, __VA_ARGS__)
#define LOGW(...) __android_log_print(ANDROID_LOG_WARN, LOG_TAG, __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, __VA_ARGS__)

namespace {

#if defined(__LP64__)
using ElfPhdr = Elf64_Phdr;
using ElfDyn = Elf64_Dyn;
using ElfSym = Elf64_Sym;
using ElfRela = Elf64_Rela;
using ElfRel = Elf64_Rel;
#define ELF_R_SYM(info) ELF64_R_SYM(info)
#define ELF_R_TYPE(info) ELF64_R_TYPE(info)
#ifndef R_AARCH64_JUMP_SLOT
#define R_AARCH64_JUMP_SLOT 1026
#endif
#ifndef R_AARCH64_GLOB_DAT
#define R_AARCH64_GLOB_DAT 1025
#endif
constexpr uint32_t kJumpSlotType = R_AARCH64_JUMP_SLOT;
constexpr uint32_t kGlobDatType = R_AARCH64_GLOB_DAT;
#else
using ElfPhdr = Elf32_Phdr;
using ElfDyn = Elf32_Dyn;
using ElfSym = Elf32_Sym;
using ElfRela = Elf32_Rela;
using ElfRel = Elf32_Rel;
#define ELF_R_SYM(info) ELF32_R_SYM(info)
#define ELF_R_TYPE(info) ELF32_R_TYPE(info)
#ifndef R_ARM_JUMP_SLOT
#define R_ARM_JUMP_SLOT 22
#endif
#ifndef R_ARM_GLOB_DAT
#define R_ARM_GLOB_DAT 21
#endif
constexpr uint32_t kJumpSlotType = R_ARM_JUMP_SLOT;
constexpr uint32_t kGlobDatType = R_ARM_GLOB_DAT;
#endif

// 0 = realtime (pass-through), 1 = offset (real + offset_seconds)
std::atomic<int32_t> g_clock_mode{0};
std::atomic<int64_t> g_offset_seconds{0};

using GetTimeOfDayFn = int (*)(struct timeval*, struct timezone*);
std::atomic<GetTimeOfDayFn> g_orig_gettimeofday{nullptr};

pthread_mutex_t g_patch_mutex = PTHREAD_MUTEX_INITIALIZER;
std::atomic<bool> g_il2cpp_found{false};
std::atomic<int32_t> g_patched_slots{0};
std::atomic<int32_t> g_last_errno{0};
std::atomic<int64_t> g_hook_hits{0};

int HookGetTimeOfDay(struct timeval* tv, struct timezone* tz) {
    g_hook_hits.fetch_add(1, std::memory_order_relaxed);
    GetTimeOfDayFn orig = g_orig_gettimeofday.load(std::memory_order_acquire);
    if (!orig) {
        orig = &gettimeofday;
    }
    int ret = orig(tv, tz);
    if (ret == 0 && tv != nullptr) {
        int32_t mode = g_clock_mode.load(std::memory_order_acquire);
        if (mode == 1) {
            int64_t off = g_offset_seconds.load(std::memory_order_acquire);
            tv->tv_sec = static_cast<decltype(tv->tv_sec)>(static_cast<int64_t>(tv->tv_sec) + off);
        }
    }
    return ret;
}

bool MatchesLibIl2Cpp(const char* path) {
    if (!path || path[0] == '\0') {
        return false;
    }
    const char* target = "libil2cpp.so";
    size_t plen = std::strlen(path);
    size_t tlen = std::strlen(target);
    if (plen == tlen) {
        return std::strcmp(path, target) == 0;
    }
    if (plen > tlen && path[plen - tlen - 1] == '/') {
        return std::strcmp(path + plen - tlen, target) == 0;
    }
    return false;
}

uintptr_t ToMemAddr(uintptr_t bias, uintptr_t max_vaddr, uintptr_t ptr) {
    if (ptr == 0) {
        return 0;
    }
    return (ptr < max_vaddr) ? (bias + ptr) : ptr;
}

int QueryPageProt(uintptr_t addr) {
    FILE* fp = std::fopen("/proc/self/maps", "re");
    if (!fp) {
        return -1;
    }
    int result = -1;
    char line[512];
    while (std::fgets(line, sizeof(line), fp) != nullptr) {
        unsigned long long start = 0;
        unsigned long long end = 0;
        char perms[8] = {};
        if (std::sscanf(line, "%llx-%llx %4s", &start, &end, perms) == 3) {
            if (addr >= static_cast<uintptr_t>(start) && addr < static_cast<uintptr_t>(end)) {
                int prot = 0;
                if (perms[0] == 'r') prot |= PROT_READ;
                if (perms[1] == 'w') prot |= PROT_WRITE;
                if (perms[2] == 'x') prot |= PROT_EXEC;
                result = prot;
                break;
            }
        }
    }
    std::fclose(fp);
    return result;
}

bool PatchGotSlot(uintptr_t slot_addr, uintptr_t module_start, uintptr_t module_end) {
    void** slot = reinterpret_cast<void**>(slot_addr);
    void* target_fn = reinterpret_cast<void*>(&HookGetTimeOfDay);
    void* current = __atomic_load_n(slot, __ATOMIC_ACQUIRE);
    if (current == target_fn) {
        return true;
    }

    long raw_page_sz = sysconf(_SC_PAGESIZE);
    size_t page_sz = raw_page_sz > 0 ? static_cast<size_t>(raw_page_sz) : 4096U;
    uintptr_t page_start = slot_addr & ~(static_cast<uintptr_t>(page_sz) - 1U);

    int orig_prot = QueryPageProt(slot_addr);
    if (orig_prot < 0) {
        orig_prot = PROT_READ;
    }
    bool need_mprotect = (orig_prot & PROT_WRITE) == 0;
    if (need_mprotect) {
        if (mprotect(reinterpret_cast<void*>(page_start), page_sz, orig_prot | PROT_WRITE) != 0) {
            int err = errno;
            g_last_errno.store(err, std::memory_order_release);
            LOGE("mprotect(RW) failed for %p (page=%p size=%zu): errno=%d (%s)",
                 slot, reinterpret_cast<void*>(page_start), page_sz, err, std::strerror(err));
            return false;
        }
    }

    current = __atomic_load_n(slot, __ATOMIC_ACQUIRE);
    if (current != target_fn) {
        // Record real libc implementation if slot is already bound outside libil2cpp.so;
        // otherwise keep libc fallback resolved from our own module.
        uintptr_t cur_va = reinterpret_cast<uintptr_t>(current);
        if (current != nullptr && !(cur_va >= module_start && cur_va < module_end)) {
            GetTimeOfDayFn expected = nullptr;
            g_orig_gettimeofday.compare_exchange_strong(
                expected, reinterpret_cast<GetTimeOfDayFn>(current), std::memory_order_acq_rel);
        } else {
            GetTimeOfDayFn libc_fn = reinterpret_cast<GetTimeOfDayFn>(dlsym(RTLD_DEFAULT, "gettimeofday"));
            if (!libc_fn || libc_fn == &HookGetTimeOfDay) {
                libc_fn = &gettimeofday;
            }
            GetTimeOfDayFn expected = nullptr;
            g_orig_gettimeofday.compare_exchange_strong(expected, libc_fn, std::memory_order_acq_rel);
        }
        __atomic_store_n(slot, target_fn, __ATOMIC_SEQ_CST);
    }

    if (need_mprotect) {
        if (mprotect(reinterpret_cast<void*>(page_start), page_sz, orig_prot) != 0) {
            LOGW("Failed restoring page protection on %p: errno=%d",
                 reinterpret_cast<void*>(page_start), errno);
        }
    }
    return true;
}

template <typename RelEntry>
int ScanRelocTable(uintptr_t bias,
                   uintptr_t module_start,
                   uintptr_t module_end,
                   const ElfSym* symtab,
                   const char* strtab,
                   size_t strsz,
                   const RelEntry* rels,
                   size_t byte_size,
                   bool match_glob_dat) {
    if (!rels || byte_size < sizeof(RelEntry)) {
        return 0;
    }
    int patched = 0;
    size_t count = byte_size / sizeof(RelEntry);
    for (size_t i = 0; i < count; ++i) {
        uint32_t rtype = static_cast<uint32_t>(ELF_R_TYPE(rels[i].r_info));
        if (rtype != kJumpSlotType && !(match_glob_dat && rtype == kGlobDatType)) {
            continue;
        }
        uint32_t sym_idx = static_cast<uint32_t>(ELF_R_SYM(rels[i].r_info));
        uint32_t st_name = symtab[sym_idx].st_name;
        if (st_name == 0 || (strsz > 0 && st_name >= strsz)) {
            continue;
        }
        if (std::strcmp(strtab + st_name, "gettimeofday") != 0) {
            continue;
        }
        uintptr_t slot_addr = bias + static_cast<uintptr_t>(rels[i].r_offset);
        if (PatchGotSlot(slot_addr, module_start, module_end)) {
            ++patched;
            LOGI("Patched libil2cpp.so GOT slot %p for gettimeofday", reinterpret_cast<void*>(slot_addr));
        }
    }
    return patched;
}

int DlIterateIl2CppCallback(struct dl_phdr_info* info, size_t /*size*/, void* /*data*/) {
    if (!info || !MatchesLibIl2Cpp(info->dlpi_name)) {
        return 0;
    }
    g_il2cpp_found.store(true, std::memory_order_release);

    uintptr_t bias = static_cast<uintptr_t>(info->dlpi_addr);
    uintptr_t min_vaddr = UINTPTR_MAX;
    uintptr_t max_vaddr = 0;
    const ElfPhdr* dyn_phdr = nullptr;

    for (ElfW(Half) i = 0; i < info->dlpi_phnum; ++i) {
        const ElfPhdr& ph = info->dlpi_phdr[i];
        if (ph.p_type == PT_LOAD) {
            if (ph.p_vaddr < min_vaddr) min_vaddr = ph.p_vaddr;
            if (ph.p_vaddr + ph.p_memsz > max_vaddr) max_vaddr = ph.p_vaddr + ph.p_memsz;
        } else if (ph.p_type == PT_DYNAMIC) {
            dyn_phdr = &ph;
        }
    }

    if (!dyn_phdr || min_vaddr == UINTPTR_MAX || max_vaddr <= min_vaddr) {
        LOGW("Invalid ELF headers in %s", info->dlpi_name);
        return 1;
    }

    uintptr_t module_start = bias + min_vaddr;
    uintptr_t module_end = bias + max_vaddr;
    const ElfDyn* dyn = reinterpret_cast<const ElfDyn*>(bias + dyn_phdr->p_vaddr);

    uintptr_t symtab_raw = 0;
    uintptr_t strtab_raw = 0;
    size_t strsz = 0;
    uintptr_t jmprel_raw = 0;
    size_t pltrelsz = 0;
    int64_t pltrel_kind = 0;
    uintptr_t rela_raw = 0;
    size_t relasz = 0;
    uintptr_t rel_raw = 0;
    size_t relsz = 0;

    for (const ElfDyn* d = dyn; d->d_tag != DT_NULL; ++d) {
        switch (d->d_tag) {
            case DT_SYMTAB:
                symtab_raw = static_cast<uintptr_t>(d->d_un.d_ptr);
                break;
            case DT_STRTAB:
                strtab_raw = static_cast<uintptr_t>(d->d_un.d_ptr);
                break;
            case DT_STRSZ:
                strsz = static_cast<size_t>(d->d_un.d_val);
                break;
            case DT_JMPREL:
                jmprel_raw = static_cast<uintptr_t>(d->d_un.d_ptr);
                break;
            case DT_PLTRELSZ:
                pltrelsz = static_cast<size_t>(d->d_un.d_val);
                break;
            case DT_PLTREL:
                pltrel_kind = static_cast<int64_t>(d->d_un.d_val);
                break;
            case DT_RELA:
                rela_raw = static_cast<uintptr_t>(d->d_un.d_ptr);
                break;
            case DT_RELASZ:
                relasz = static_cast<size_t>(d->d_un.d_val);
                break;
            case DT_REL:
                rel_raw = static_cast<uintptr_t>(d->d_un.d_ptr);
                break;
            case DT_RELSZ:
                relsz = static_cast<size_t>(d->d_un.d_val);
                break;
            default:
                break;
        }
    }

    const ElfSym* symtab = reinterpret_cast<const ElfSym*>(ToMemAddr(bias, max_vaddr, symtab_raw));
    const char* strtab = reinterpret_cast<const char*>(ToMemAddr(bias, max_vaddr, strtab_raw));
    if (!symtab || !strtab) {
        LOGE("Missing DT_SYMTAB/DT_STRTAB in %s", info->dlpi_name);
        return 1;
    }

    int patched = 0;
    if (jmprel_raw != 0 && pltrelsz > 0) {
        uintptr_t jmprel_addr = ToMemAddr(bias, max_vaddr, jmprel_raw);
        if (pltrel_kind == DT_RELA) {
            patched += ScanRelocTable(
                bias, module_start, module_end, symtab, strtab, strsz,
                reinterpret_cast<const ElfRela*>(jmprel_addr), pltrelsz, false);
        } else if (pltrel_kind == DT_REL) {
            patched += ScanRelocTable(
                bias, module_start, module_end, symtab, strtab, strsz,
                reinterpret_cast<const ElfRel*>(jmprel_addr), pltrelsz, false);
        }
    }

    if (patched == 0 && rela_raw != 0 && relasz > 0) {
        patched += ScanRelocTable(
            bias, module_start, module_end, symtab, strtab, strsz,
            reinterpret_cast<const ElfRela*>(ToMemAddr(bias, max_vaddr, rela_raw)), relasz, true);
    }
    if (patched == 0 && rel_raw != 0 && relsz > 0) {
        patched += ScanRelocTable(
            bias, module_start, module_end, symtab, strtab, strsz,
            reinterpret_cast<const ElfRel*>(ToMemAddr(bias, max_vaddr, rel_raw)), relsz, true);
    }

    g_patched_slots.store(patched, std::memory_order_release);
    if (patched == 0) {
        LOGW("Scanned %s but found 0 gettimeofday GOT slots", info->dlpi_name);
    }
    return 1;
}

bool TryInstallIl2CppTimeHook() {
    pthread_mutex_lock(&g_patch_mutex);
    g_il2cpp_found.store(false, std::memory_order_release);
    g_patched_slots.store(0, std::memory_order_release);
    dl_iterate_phdr(DlIterateIl2CppCallback, nullptr);
    int32_t patched = g_patched_slots.load(std::memory_order_acquire);
    pthread_mutex_unlock(&g_patch_mutex);
    return patched > 0;
}

}  // namespace

extern "C" {

JNIEXPORT jint JNICALL JNI_OnLoad(JavaVM* /*vm*/, void* /*reserved*/) {
    LOGI("librotaenotime.so loaded");
    return JNI_VERSION_1_6;
}

JNIEXPORT jboolean JNICALL
Java_floriserver_helper_TimeHookBridge_nativeInstallIl2CppTimeHook(JNIEnv* /*env*/, jclass /*clazz*/) {
    return TryInstallIl2CppTimeHook() ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT void JNICALL
Java_floriserver_helper_TimeHookBridge_nativeSetClockConfig(
        JNIEnv* /*env*/, jclass /*clazz*/, jint mode, jlong offset_seconds) {
    if (mode != 1) {
        mode = 0;
        offset_seconds = 0;
    }
    g_offset_seconds.store(static_cast<int64_t>(offset_seconds), std::memory_order_release);
    g_clock_mode.store(static_cast<int32_t>(mode), std::memory_order_release);
    LOGI("Updated time hook config: mode=%d offset=%lld",
         static_cast<int>(mode),
         static_cast<long long>(offset_seconds));
}

JNIEXPORT jstring JNICALL
Java_floriserver_helper_TimeHookBridge_nativeGetStatusSummary(JNIEnv* env, jclass /*clazz*/) {
    char buf[256];
    std::snprintf(
        buf,
        sizeof(buf),
        "il2cppFound=%d patchedSlots=%d mode=%d offsetSec=%lld hits=%lld lastErr=%d",
        g_il2cpp_found.load(std::memory_order_acquire) ? 1 : 0,
        g_patched_slots.load(std::memory_order_acquire),
        g_clock_mode.load(std::memory_order_acquire),
        static_cast<long long>(g_offset_seconds.load(std::memory_order_acquire)),
        static_cast<long long>(g_hook_hits.load(std::memory_order_relaxed)),
        g_last_errno.load(std::memory_order_acquire));
    return env->NewStringUTF(buf);
}

}  // extern "C"
