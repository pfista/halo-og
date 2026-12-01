/*
UPDATE.H

What the desktop self-updater (updater.c) needs of the system: a download
over HTTPS, and putting files in place of the running game's and starting
it again. posix_update.c does it on Linux (Mbed TLS, the system's
certificate authorities), win32_update.c on Windows (WinHTTP). The Android
app updates itself in Java (port/android).

Only integers and strings cross here: the two sides are compiled with
different structure layouts.
*/

#ifndef UPDATE_H
#define UPDATE_H

/* bytes received so far, of total (0 when the size is not known) */
typedef void (*update_progress_proc)(void *context, unsigned long long received, unsigned long long total);

/* fetches the https:// url (following redirects) into the file at path,
with the certificate and host name checked; 1 on success, else 0 and why in
error */
int update_download(const char *url, const char *path, update_progress_proc progress, void *context,
	char *error, int error_size);

/* Bounded content downloads: reject oversized bodies before writing each chunk,
and refuse redirects. Zero maximum preserves the updater's unbounded redirect
behavior. Callers supply a fresh private temporary file, never a user file. */
int update_download_limited(const char *url, const char *path, unsigned long long maximum_bytes,
	update_progress_proc progress, void *context, char *error, int error_size);

/* Release archives may redirect to the asset host while retaining their signed size limit. */
int update_download_with_policy(const char *url, const char *path, unsigned long long maximum_bytes, int follow_redirects,
	update_progress_proc progress, void *context, char *error, int error_size);

/* the full path of this executable; 1 on success */
int update_executable_path(char *path, int size);

/* puts the file at new_path in place of the one at path, which is renamed
to old_path first (a running executable can be renamed, not overwritten),
keeping its permissions; 1 on success */
int update_replace_file(const char *path, const char *new_path, const char *old_path);

/* deletes the file (or empty folder) at path, if there is one */
void update_delete_file(const char *path);

/* makes the directory at path, if there is none; 1 when it is there */
int update_make_directory(const char *path);

/* Fresh owner-only temporary directory for bounded metadata. Never reuses an
existing path. The caller removes its own files and then this directory. */
int update_make_private_temporary_directory(char *path, int size);

/* starts the executable at path as a process of its own, with no arguments,
this process's environment and none of its files; 1 on success */
int update_launch(const char *path);

#endif
