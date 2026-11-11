import 'package:flutter/material.dart';

const onenotesTeal = Color(0xFF087F78);
const onenotesNavy = Color(0xFF0B2438);
const onenotesCanvas = Color(0xFFF3F7F8);

ThemeData buildOneNotesTheme() {
  final scheme = ColorScheme.fromSeed(
    seedColor: onenotesTeal,
    brightness: Brightness.light,
    primary: onenotesTeal,
    secondary: const Color(0xFF28A99F),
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
        side: const BorderSide(color: Color(0xFFE1EAEC)),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(0, 54),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: Colors.white,
      contentPadding: const EdgeInsets.symmetric(horizontal: 18, vertical: 17),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(16),
        borderSide: const BorderSide(color: Color(0xFFD6E2E5)),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(16),
        borderSide: const BorderSide(color: Color(0xFFD6E2E5)),
      ),
    ),
  );
}
