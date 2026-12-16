Kiln OS for the Elegoo Neptune 4 Max: mainboard firmware (Klipper @MCU_VERSION@)

A printer that ran Elegoo's firmware needs this ONCE, at the first install.
Kiln OS is built and tested only with its own mainboard firmware: without
this step the web page opens with a note about the mainboard; don't print
before it is gone.

  1. Take a microSD card formatted FAT32 (cards of 32 GB or less come
     that way).
  2. Copy elegoo_k1.bin AND X_4.bin from this folder to the card, next to
     each other, not inside a folder. They are the same firmware under the
     two names the mainboard looks for.
  3. Printer switched off, nothing in its front USB port: put the card in
     the mainboard's own microSD slot (front panel, beside the USB-C
     socket; on the Max it is behind the front cover).
  4. Switch the printer on and wait two minutes. The mainboard takes the
     file by itself; nothing on the screen says so.
  5. Switch off, take the card out, switch on.

It worked when the printer's web page (System) shows an "mcu" version that
ends in -kiln. A file renamed to .CUR on the card is a sign, not proof.

Only for the Neptune 4 Max (and Plus) with mainboard ZNP-K1 V2.0. The full
guide, and the way back to Elegoo's firmware: docs/neptune4max/install.md
and docs/neptune4max/return-to-stock.md in the Kiln OS repository.

A Kiln OS update does not rewrite the mainboard by itself. When an update
brings a newer firmware, "neptune-flash-mcu mainboard" over SSH writes it
without a card; the card always works as the fallback.
