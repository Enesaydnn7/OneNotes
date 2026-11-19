import 'package:flutter/material.dart';

// Marka: onenotes.ai ile aynı — siyah ana renk, açık yeşil vurgu, sıcak gri zemin.
const onenotesTeal = Color(0xFF0D0D0D);
const onenotesLime = Color(0xFFC2F26F);
const onenotesNavy = Color(0xFF0D0D0D);
const onenotesCanvas = Color(0xFFF5F5F4);

ThemeData buildOneNotesTheme() {
  final scheme = ColorScheme.fromSeed(
    seedColor: onenotesTeal,
    brightness: Brightness.light,
    primary: onenotesTeal,
    secondary: onenotesLime,
    onSecondary: onenotesNavy,
    surface: Colors.white,
    error: const Color(0xFFC43C3C),
  );
  return ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    scaffoldBackgroundColor: onenotesCanvas,
    fontFamily: 'sans-serif',
    appBarTheme: const AppBarTheme(
      backgroundColor: onenotesCanvas,
      foregroundColor: onenotesNavy,
      elevation: 0,
      centerTitle: false,
    ),
    cardTheme: CardThemeData(
      color: Colors.white,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(22),
        side: const BorderSide(color: Color(0xFFE6E6E2)),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(0, 54),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(999)),
        textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: Colors.white,
      contentPadding: const EdgeInsets.symmetric(horizontal: 18, vertical: 17),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(16),
        borderSide: const BorderSide(color: Color(0xFFDADAD5)),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(16),
        borderSide: const BorderSide(color: Color(0xFFDADAD5)),
      ),
    ),
  );
}
