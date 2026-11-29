CC ?= cc
AR ?= ar
CFLAGS ?= -O1 -Wall
BUILD := build
MODS := core util app

CPPFLAGS += -Iinclude -I$(BUILD) -MMD -MP

$(foreach m,$(MODS),$(eval SRC_$(m) := $$(sort $$(wildcard src/$(m)/*.c))))
$(foreach m,$(MODS),$(eval OBJ_$(m) := $$(patsubst src/%.c,$(BUILD)/obj/%.o,$$(SRC_$(m)))))
ALL_OBJ := $(foreach m,$(MODS),$(OBJ_$(m))) $(BUILD)/obj/tests/selftest.o

.PHONY: all test clean FORCE
.DELETE_ON_ERROR:

all: $(BUILD)/bin/app $(BUILD)/lib/libcore.a $(BUILD)/lib/libutil.a

test: $(BUILD)/bin/selftest
	$(BUILD)/bin/selftest

$(BUILD)/gen/version.h: VERSION tools/genver.sh
	@mkdir -p $(dir $@)
	sh tools/genver.sh VERSION $@

# The generated header must exist before the first compile; real dependencies come from the .d files.
$(ALL_OBJ): $(wildcard include/*/*.h) $(BUILD)/gen/version.h

$(BUILD)/obj/%.o: src/%.c
	@mkdir -p $(dir $@)
	$(CC) $(CPPFLAGS) $(CFLAGS) -c $< -o $@

$(BUILD)/obj/tests/selftest.o: tests/selftest.c
	@mkdir -p $(dir $@)
	$(CC) $(CPPFLAGS) $(CFLAGS) -c $< -o $@

# The member list is part of the library's inputs, so a deleted source file rebuilds it.
define LIB_RULE
$$(BUILD)/lib/lib$(1).list: FORCE
	@mkdir -p $$(dir $$@)
	@echo '$$(OBJ_$(1))' > $$@.new; if cmp -s $$@.new $$@; then rm -f $$@.new; else mv $$@.new $$@; fi

$$(BUILD)/lib/lib$(1).a: $$(OBJ_$(1)) $$(BUILD)/lib/lib$(1).list
	rm -f $$@
	$$(AR) rcs $$@ $$(OBJ_$(1))
endef
$(foreach m,core util,$(eval $(call LIB_RULE,$(m))))

FORCE:

$(BUILD)/bin/app: $(OBJ_app) $(BUILD)/lib/libutil.a $(BUILD)/lib/libcore.a
	@mkdir -p $(dir $@)
	$(CC) $(LDFLAGS) -o $@ $(OBJ_app) -L$(BUILD)/lib -lutil -lcore

$(BUILD)/bin/selftest: $(BUILD)/obj/tests/selftest.o $(BUILD)/lib/libutil.a $(BUILD)/lib/libcore.a
	@mkdir -p $(dir $@)
	$(CC) $(LDFLAGS) -o $@ $< -L$(BUILD)/lib -lutil -lcore

clean:
	rm -rf $(BUILD)

-include $(ALL_OBJ:.o=.d)
