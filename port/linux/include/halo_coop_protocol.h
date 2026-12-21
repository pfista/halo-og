#ifndef HALO_COOP_PROTOCOL_H
#define HALO_COOP_PROTOCOL_H

/* Two campaign starts, one player per machine. Distinct discovery version
   keeps clients without campaign replication out of this experimental mode. */
#define HALO_COOP_PLAYERS 2
#define HALO_COOP_ADVERTISED_VERSION 0xC001u

/* Directory mode only. Campaign sessions have no competitive game engine. */
#define HALO_DIRECTORY_COOP 6
#define HALO_DIRECTORY_COOP_NAME "Co-op"

/* Reliable hello, sent before the normal join request. A direct join has
   to negotiate this too, regardless of which discovery path it used. */
/* Little-endian game data header (16 bytes, type 2), followed by an
   extension identifier, protocol revision, reserved bytes and signature. */
#define NETWORK_COOP_HELLO "\x08\x01\x7c\x01\0\0\0\0" "OGCOOP01"

#endif
