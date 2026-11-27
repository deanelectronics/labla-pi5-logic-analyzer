# Build on the Pi. Uses system piolib if installed (sudo apt install libpio-dev),
# otherwise the copy extracted to deps/root by deploy.sh.
PIOROOT ?= $(if $(wildcard /usr/include/piolib/piolib.h),/usr,$(CURDIR)/deps/root/usr)
CFLAGS  ?= -O2 -Wall -Wextra -Wno-unused-parameter
LDRPATH  = $(if $(filter /usr,$(PIOROOT)),,-Wl,-rpath,$(PIOROOT)/lib/aarch64-linux-gnu)

labla_engine: labla_engine.c
	$(CC) $(CFLAGS) -o $@ $< -I$(PIOROOT)/include/piolib -L$(PIOROOT)/lib/aarch64-linux-gnu -lpio -lm $(LDRPATH)

clean:
	rm -f labla_engine
